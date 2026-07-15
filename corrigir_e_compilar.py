import os
import subprocess
import sys

# Código correto da Versão 3.0 (Tkinter Puro)
CODIGO_CORRETO = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GLPI QR Code Label Generator v3.0
Gera etiquetas de QR Code para ativos do GLPI com filtro de tipos e histórico.
Design Premium, Interface em Abas, Tabela com Seleção Individual e Threading (Não trava a interface).
"""

import sys
import os
import json
import io
import re
import requests
import urllib3
import threading
from datetime import datetime

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, scrolledtext
except ImportError:
    print("Tkinter não disponível")

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
except ImportError:
    print("ReportLab não instalado. Execute: pip install reportlab")

try:
    import qrcode
except ImportError:
    print("qrcode não instalado. Execute: pip install qrcode[pil]")

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Pillow não instalado. Execute: pip install Pillow")


# ============================================================
# CONFIGURAÇÕES DAS ETIQUETAS (em milímetros)
# ============================================================
class LabelConfig:
    """Configurações do layout da etiqueta (63x44mm, 3 colunas)"""
    LABEL_WIDTH_MM = 63
    LABEL_HEIGHT_MM = 44
    PAGE_MARGIN_LEFT_MM = 8
    PAGE_MARGIN_TOP_MM = 10
    HORIZONTAL_SPACING_MM = 2
    VERTICAL_SPACING_MM = 2
    COLS = 3
    ROWS = 6
    LOGO_SIZE_MM = 11  
    QR_SIZE_MM = 21    
    BORDER_PADDING_MM = 2.4


# ============================================================
# IDENTIDADE VISUAL POR TIPO DE ATIVO
# ============================================================
TYPE_COLORS = {
    "Computer": "#2563EB",            # Azul
    "Monitor": "#7C3AED",             # Roxo
    "Printer": "#EA580C",             # Laranja
    "NetworkEquipment": "#059669",    # Verde
    "Peripheral": "#0891B2",          # Ciano
    "Phone": "#DB2777",               # Rosa
    "Software": "#4B5563",            # Cinza Escuro
    "SoftwareLicense": "#4B5563",     # Cinza Escuro
    "Unmanaged": "#DC2626",           # Vermelho
    "Cluster": "#059669",
    "Enclosure": "#059669",
    "PDU": "#059669",
    "Rack": "#059669",
}
DEFAULT_TYPE_COLOR = "#2563EB"


def _hex_to_rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _load_font(candidates, size):
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()

_FONT_BOLD = ["arialbd.ttf", "Arial Bold.ttf", "Arial-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/Library/Fonts/Arial Bold.ttf"]
_FONT_REGULAR = ["arial.ttf", "Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial.ttf"]
_FONT_MONO = ["consola.ttf", "Consolas.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/Library/Fonts/Courier New.ttf"]


class GLPIQRGenerator:
    """Gerenciador principal da API do GLPI e PDF"""
    KNOWN_TYPES = ["Computer", "Monitor", "Printer", "NetworkEquipment", "Peripheral", "Phone", "Unmanaged"]

    def __init__(self):
        self.config = {
            "glpi_url": "",
            "app_token": "",
            "user_token": "",
            "brasao_path": "",
            "output_dir": "",
            "verify_ssl": True,
        }
        self.session_token = None
        self._location_cache = {}  

    def init_session(self, glpi_url, app_token, user_token, verify_ssl=True):
        self.config["glpi_url"] = glpi_url.rstrip("/")
        self.config["app_token"] = app_token
        self.config["user_token"] = user_token
        self.config["verify_ssl"] = verify_ssl
        self._location_cache = {}
        
        init_url = f"{self.config['glpi_url']}/apirest.php/initSession"
        headers = {
            "Content-Type": "application/json",
            "App-Token": app_token,
            "Authorization": f"user_token {user_token}"
        }
        
        try:
            resp = requests.post(init_url, headers=headers, verify=verify_ssl, timeout=20)
            if resp.status_code == 200:
                data = resp.json()
                self.session_token = data.get("session_token")
                return True, "Sessão inicializada com sucesso!"
            return False, f"Erro {resp.status_code}: {resp.text}"
        except Exception as e:
            return False, f"Erro de conexão: {str(e)}"
    
    def _api_call(self, url, params=None):
        headers = {"Content-Type": "application/json"}
        if self.config["app_token"]: headers["App-Token"] = self.config["app_token"]
        if self.session_token: headers["Session-Token"] = self.session_token
        
        try:
            resp = requests.get(url, headers=headers, params=params, verify=self.config["verify_ssl"], timeout=30)
            if resp.status_code in (200, 206):
                try:
                    data = resp.json()
                    if isinstance(data, list) and len(data) > 0 and isinstance(data[0], str): return False, data[0]
                    return True, data
                except:
                    return True, resp.text
            else:
                return False, f"HTTP {resp.status_code}"
        except Exception as e:
            return False, f"Erro de conexão: {str(e)}"
    
    def search_assets(self, limit=500, start=0):
        url = f"{self.config['glpi_url']}/apirest.php/search/AllAssets"
        params = {"range": f"{start}-{start + limit - 1}", "expand_dropdowns": "true", "get_hateoas": "false", "forcedisplay": "1,2,4,19,80"}
        success, data = self._api_call(url, params=params)
        if not success: return [], 0, str(data)
        
        results = []
        total_count = 0
        if isinstance(data, dict):
            total_count = data.get("totalcount", 0)
            results = data.get("data", [])
        elif isinstance(data, list):
            results = data
            total_count = len(data)
        return results, total_count, ""
    
    def get_item_detail(self, itemtype, item_id):
        if not itemtype or item_id in (None, ""): return None
        url = f"{self.config['glpi_url']}/apirest.php/{itemtype}/{item_id}"
        params = {"expand_dropdowns": "false", "get_hateoas": "false"}
        success, data = self._api_call(url, params=params)
        if success and isinstance(data, dict): return data
        return None

    def list_all_asset_refs(self, progress_callback=None):
        refs = []
        start = 0
        limit = 100
        total_count = None
        last_error = ""
        
        while True:
            batch, total, error_msg = self.search_assets(limit=limit, start=start)
            if total_count is None: total_count = total
            if error_msg and not batch:
                last_error = error_msg
                break
            if not batch: break
            
            for item in batch:
                if item.get("id", "") != "": 
                    refs.append({"id": item.get("id", ""), "itemtype": item.get("itemtype", "Computer")})
            
            if progress_callback and total_count: 
                progress_callback(len(refs), total_count, f"Listando ativos do banco ({len(refs)}/{total_count})...")
            if len(batch) < limit or (total_count and len(refs) >= total_count): break
            start += limit
            
        return refs, (total_count or len(refs)), last_error
    
    def _humanize_typename(self, name):
        if not name: return "Ativo"
        parts = re.split(r'[\\/]', name)
        last_part = parts[-1].strip()
        return re.sub(r'(?<!^)(?=[A-Z])', ' ', last_part).strip()

    def get_location_name(self, location_id):
        """Busca o nome descritivo da Localização no GLPI (nível final)"""
        if location_id in (None, "", "N/A"): return "N/A"
        if location_id in self._location_cache: return self._location_cache[location_id]
        
        url = f"{self.config['glpi_url']}/apirest.php/Location/{location_id}"
        success, data = self._api_call(url)
        if success and isinstance(data, dict):
            completename = data.get("completename", "N/A")
            if completename and completename != "N/A":
                name = completename.split(">")[-1].strip()
            else:
                name = data.get("name", "N/A")
            self._location_cache[location_id] = name
            return name
        return "N/A"
    
    def _process_item(self, item, itemtype):
        type_map = {
            "Computer": "Computador", "Monitor": "Monitor", "Printer": "Impressora", "NetworkEquipment": "Equipamento de Rede",
            "Peripheral": "Periferico", "Phone": "Telefone", "Software": "Software", "SoftwareLicense": "Licença de Software",
            "Unmanaged": "Não Gerenciado", "Cluster": "Cluster", "Enclosure": "Gabinete", "PDU": "PDU", "Rack": "Rack",
        }
        location_id = item["locations_id"].get("id") if isinstance(item.get("locations_id"), dict) else item.get("locations_id")
        inv_date = item.get("date_mod", item.get("date_creation", ""))
        serial = item.get("serial", "N/A")
        if not serial or str(serial).strip() == "": serial = "N/A"
        actual_type = item.get("itemtype", itemtype)
        
        return {
            "id": item.get("id", ""),
            "name": item.get("name", f"Item {item.get('id', '')}"),
            "type": actual_type,
            "type_label": type_map.get(actual_type, self._humanize_typename(actual_type)),
            "serial": serial,
            "otherserial": item.get("otherserial", "N/A"),
            "inventory_date": inv_date if inv_date else "N/A",
            "locations_id": location_id,
            "location_name": "",
            "itemtype": actual_type,
        }

    def _resolve_locations(self, assets, progress_callback=None):
        location_ids = set([a.get("locations_id") for a in assets if a.get("locations_id")])
        for i, lid in enumerate(location_ids):
            self.get_location_name(lid)
            if progress_callback: 
                progress_callback(i + 1, len(location_ids), f"Resolvendo localizações ({i+1}/{len(location_ids)})...")
        
        for asset in assets:
            lid = asset.get("locations_id")
            if lid in self._location_cache: 
                asset["location_name"] = self._location_cache[lid]
    
    def get_assets(self, chosen_types, include_others, skip_printed, history, progress_callback=None):
        if progress_callback: progress_callback(0, 100, "Conetando ao GLPI...")
        refs, total, error_msg = self.list_all_asset_refs(progress_callback)
        if error_msg and not refs:
            raise Exception(f"Erro ao buscar no GLPI: {error_msg}")
            
        filtered_refs = []
        for r in refs:
            itype = r["itemtype"]
            uid = f"{itype}_{r['id']}"
            if skip_printed and uid in history: continue
            if itype in chosen_types: filtered_refs.append(r)
            elif include_others and itype not in self.KNOWN_TYPES: filtered_refs.append(r)
        
        processed = []
        total_filtered = len(filtered_refs)
        
        for i, ref in enumerate(filtered_refs):
            detail = self.get_item_detail(ref["itemtype"], ref["id"])
            if detail:
                asset_data = self._process_item(detail, ref["itemtype"])
            else:
                asset_data = {
                    "id": ref["id"], "name": f"Item {ref['id']}", "type": ref["itemtype"], 
                    "type_label": self._humanize_typename(ref["itemtype"]), "serial": "N/A", 
                    "otherserial": "N/A", "inventory_date": "N/A", "locations_id": None, 
                    "location_name": "", "itemtype": ref["itemtype"],
                }
            processed.append(asset_data)
            if progress_callback: 
                progress_callback(i + 1, total_filtered, f"Carregando detalhes ({i + 1}/{total_filtered})...")
        
        self._resolve_locations(processed, progress_callback)
        return processed
    
    def generate_qr_code(self, data, size_mm=21):
        qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=1)
        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        size_px = int(size_mm * 11.81)
        return img.resize((size_px, size_px), Image.LANCZOS)
    
    def load_brasao(self, path):
        if not path or not os.path.exists(path): return None
        try:
            img = Image.open(path)
            size_px = int(LabelConfig.LOGO_SIZE_MM * 11.81)
            return img.resize((size_px, size_px), Image.LANCZOS)
        except Exception: return None
    
    def _get_url_path_for_itemtype(self, itemtype):
        url_map = {
            "Computer": "/front/computer.form.php", "Monitor": "/front/monitor.form.php",
            "Printer": "/front/printer.form.php", "NetworkEquipment": "/front/networkequipment.form.php",
            "Peripheral": "/front/peripheral.form.php", "Phone": "/front/phone.form.php",
            "Software": "/front/software.form.php", "Unmanaged": "/front/unmanaged.form.php",
        }
        return url_map.get(itemtype, "/front/computer.form.php")
    
    def _fit_font(self, draw, text, font_candidates, start_size, min_size, max_width):
        size = start_size
        while size > min_size:
            fnt = _load_font(font_candidates, size)
            if draw.textbbox((0, 0), text, font=fnt)[2] <= max_width: return fnt
            size -= 1
        return _load_font(font_candidates, min_size)

    def _ellipsize(self, draw, text, font, max_width):
        text = str(text)
        if draw.textbbox((0, 0), text, font=font)[2] <= max_width: return text
        while text and draw.textbbox((0, 0), text + "…", font=font)[2] > max_width: text = text[:-1]
        return text + "…"

    def create_label_image(self, asset_data, brasao_img):
        width_px, height_px = int(LabelConfig.LABEL_WIDTH_MM * 11.81), int(LabelConfig.LABEL_HEIGHT_MM * 11.81)
        itemtype = asset_data.get("itemtype", "Computer")
        accent_rgb = _hex_to_rgb(TYPE_COLORS.get(itemtype, DEFAULT_TYPE_COLOR))

        img = Image.new('RGB', (width_px, height_px), 'white')
        draw = ImageDraw.Draw(img)
        padding = int(LabelConfig.BORDER_PADDING_MM * 11.81)
        radius_val = int(2.0 * 11.81)

        # 1. Cabeçalho Colorido
        banner_height = 80
        draw.rounded_rectangle([0, 0, width_px - 1, banner_height], radius=radius_val, fill=accent_rgb)
        draw.rectangle([0, 35, width_px - 1, banner_height], fill=accent_rgb)

        asset_name = asset_data.get("name", "N/A")
        f_name_fit = self._fit_font(draw, asset_name, _FONT_BOLD, 36, 18, width_px - 40)
        draw.text((width_px // 2, banner_height // 2), asset_name, fill="#FFFFFF", font=f_name_fit, anchor="mm")

        # 2. Moldura/Borda do Ativo
        draw.rounded_rectangle([0, 0, width_px - 1, height_px - 1], radius=radius_val, outline=accent_rgb, width=4)

        f_type = _load_font(_FONT_BOLD, 30)
        f_label = _load_font(_FONT_BOLD, 26)
        f_value = _load_font(_FONT_REGULAR, 26)
        f_id = _load_font(_FONT_BOLD, 18)

        # Divisória vertical
        div_x = padding + int(26 * 11.81)
        draw.line([(div_x, banner_height), (div_x, height_px - padding)], fill="#CCCCCC")

        # 3. Logo (Brasão)
        logo_size = int(LabelConfig.LOGO_SIZE_MM * 11.81)
        logo_x = (div_x - logo_size) // 2
        logo_y = banner_height + 15
        
        if brasao_img:
            try:
                b = brasao_img.convert("RGBA")
                alpha_mask = b.split()[3] 
                img.paste(b, (logo_x, logo_y), mask=alpha_mask)
            except Exception:
                img.paste(brasao_img, (logo_x, logo_y))
        else:
            draw.rounded_rectangle([logo_x, logo_y, logo_x + logo_size, logo_y + logo_size], outline="#DDDDDD")

        # QR Code
        qr_size = int(LabelConfig.QR_SIZE_MM * 11.81)
        qr_x = (div_x - qr_size) // 2
        qr_y = height_px - padding - qr_size - 10
        
        qr_data = f"{self.config['glpi_url']}{self._get_url_path_for_itemtype(itemtype)}?id={asset_data['id']}"
        img.paste(self.generate_qr_code(qr_data, qr_size / 11.81), (qr_x, qr_y))

        # 4. Detalhes (Fontes Ampliadas)
        info_x = div_x + 15
        info_w = width_px - info_x - padding
        ty = banner_height + 25

        # A. Categoria
        type_str = asset_data.get("type_label", itemtype).upper()
        draw.text((info_x, ty), type_str, fill=accent_rgb, font=f_type)
        ty += 50

        # B. Patrimônio (Patr)
        patrimonio = str(asset_data.get("otherserial", "N/A"))
        if patrimonio.strip() == "": patrimonio = "N/A"
        draw.text((info_x, ty), "Patr:", fill="#000000", font=f_label)
        lw_patr = draw.textbbox((0, 0), "Patr: ", font=f_label)[2]
        f_pat_fit = self._fit_font(draw, patrimonio, _FONT_BOLD, 26, 16, info_w - lw_patr)
        draw.text((info_x + lw_patr, ty), patrimonio, fill="#000000", font=f_pat_fit)
        ty += 50

        # C. Número de Série (S/N)
        serial = str(asset_data.get("serial", "N/A"))
        if serial.strip() == "": serial = "N/A"
        draw.text((info_x, ty), "S/N:", fill="#000000", font=f_label)
        lw_sn = draw.textbbox((0, 0), "S/N: ", font=f_label)[2]
        f_ser_fit = self._fit_font(draw, serial, _FONT_BOLD, 26, 14, info_w - lw_sn)
        draw.text((info_x + lw_sn, ty), serial, fill="#000000", font=f_ser_fit)
        ty += 50

        # D. Data de Inventário (Inv)
        inv_str = asset_data.get("inventory_date", "N/A")[:10]
        if len(inv_str) == 10 and "-" in inv_str:
            try: inv_str = datetime.strptime(inv_str, "%Y-%m-%d").strftime("%d/%m/%Y")
            except: pass
        draw.text((info_x, ty), "Inv:", fill="#000000", font=f_label)
        lw_inv = draw.textbbox((0, 0), "Inv: ", font=f_label)[2]
        draw.text((info_x + lw_inv, ty), inv_str, fill="#000000", font=f_value)
        ty += 50

        # E. Localização (Local) - Mantido limpo sem Entidade abaixo!
        location = asset_data.get("location_name", "N/A") or "N/A"
        if location.strip() == "": location = "N/A"
        draw.text((info_x, ty), "Local:", fill="#000000", font=f_label)
        lw_loc = draw.textbbox((0, 0), "Local: ", font=f_label)[2]
        f_loc_fit = self._fit_font(draw, location, _FONT_BOLD, 26, 14, info_w - lw_loc)
        draw.text((info_x + lw_loc, ty), self._ellipsize(draw, location, f_loc_fit, info_w - lw_loc), fill="#000000", font=f_loc_fit)

        # F. ID do GLPI
        id_text = f"ID: {asset_data.get('id', '')}"
        tw = draw.textbbox((0, 0), id_text, font=f_id)[2]
        draw.text((width_px - padding - tw - 10, height_px - padding - 20), id_text, fill="#000000", font=f_id)

        return img
    
    def generate_pdf(self, assets, output_path, progress_callback=None):
        config = LabelConfig()
        brasao_img = self.load_brasao(self.config.get("brasao_path", ""))
        c = canvas.Canvas(output_path, pagesize=A4)
        for idx, asset in enumerate(assets):
            pos_in_page = idx % (config.COLS * config.ROWS)
            if pos_in_page == 0 and idx > 0: c.showPage()
            
            row, col = pos_in_page // config.COLS, pos_in_page % config.COLS
            current_y = 297 - config.PAGE_MARGIN_TOP_MM
            label_x = config.PAGE_MARGIN_LEFT_MM + col * (config.LABEL_WIDTH_MM + config.HORIZONTAL_SPACING_MM)
            current_y_pos = current_y - row * (config.LABEL_HEIGHT_MM + config.VERTICAL_SPACING_MM)
            
            img_bytes = io.BytesIO()
            self.create_label_image(asset, brasao_img).save(img_bytes, format='PNG')
            img_bytes.seek(0)
            
            c.drawImage(ImageReader(img_bytes), label_x * mm, (current_y_pos - config.LABEL_HEIGHT_MM) * mm, width=config.LABEL_WIDTH_MM * mm, height=config.LABEL_HEIGHT_MM * mm)
            img_bytes.close()
            if progress_callback: 
                progress_callback(idx + 1, len(assets), f"Escrevendo etiqueta {idx + 1}/{len(assets)} no PDF...")
        c.save()
        return output_path
    
    def close_session(self):
        if self.session_token:
            try: 
                requests.get(f"{self.config['glpi_url']}/apirest.php/killSession", 
                             headers={"Content-Type": "application/json", "App-Token": self.config["app_token"], "Session-Token": self.session_token}, 
                             verify=self.config["verify_ssl"], timeout=5)
            except: pass
            self.session_token = None


class GLPIQRApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("GLPI QR Code Professional v3.0")
        self.root.geometry("980x850") 
        self.root.minsize(900, 750)
        self.generator = GLPIQRGenerator()
        
        self.config_file = os.path.join(os.path.expanduser("~"), "glpi_qr_config.json")
        self.history_file = os.path.join(os.path.expanduser("~"), "glpi_printed_history.json")
        
        self.all_downloaded_assets = []  # Armazena todos os dados vindos do GLPI
        self._apply_theme()
        self._create_widgets()
        self.load_config()

    def _apply_theme(self):
        self.style = ttk.Style()
        self.style.theme_use("clam")
        
        # Paleta de Cores Slate/Indigo
        self.style.configure(".", background="#F8FAFC", foreground="#1E293B", font=("Segoe UI", 10))
        self.style.configure("TFrame", background="#F8FAFC")
        self.style.configure("TLabel", background="#F8FAFC", foreground="#334155")
        
        # Abas (Notebook)
        self.style.configure("TNotebook", background="#E2E8F0", borderwidth=0)
        self.style.configure("TNotebook.Tab", background="#CBD5E1", foreground="#475569", padding=[15, 6], font=("Segoe UI", 10, "bold"))
        self.style.map("TNotebook.Tab", background=[("selected", "#F8FAFC")], foreground=[("selected", "#0F172A")])
        
        # Botões Customizados
        self.style.configure("Primary.TButton", background="#2563EB", foreground="white", font=("Segoe UI", 10, "bold"), padding=[12, 6])
        self.style.map("Primary.TButton", background=[("active", "#1D4ED8"), ("disabled", "#CBD5E1")], foreground=[("disabled", "#94A3B8")])
        
        self.style.configure("Secondary.TButton", background="#0EA5E9", foreground="white", font=("Segoe UI", 9, "bold"), padding=[8, 4])
        self.style.map("Secondary.TButton", background=[("active", "#0284C7"), ("disabled", "#CBD5E1")])
        
        # Tabela (Treeview)
        self.style.configure("Treeview", background="white", fieldbackground="white", foreground="#334155", rowheight=26, font=("Segoe UI", 9))
        self.style.configure("Treeview.Heading", background="#F1F5F9", foreground="#0F172A", font=("Segoe UI", 9, "bold"))
        self.style.map("Treeview", background=[("selected", "#E2E8F0")], foreground=[("selected", "#0F172A")])

    def _create_widgets(self):
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        self.tab_config = ttk.Frame(self.notebook, padding=15)
        self.tab_generator = ttk.Frame(self.notebook, padding=15)
        
        self.notebook.add(self.tab_config, text=" ⚙️ CONFIGURAÇÕES ")
        self.notebook.add(self.tab_generator, text=" 🏷️ GERADOR DE ETIQUETAS ")
        
        # ==========================================
        # CONTEÚDO DA ABA 1: CONFIGURAÇÕES
        # ==========================================
        conn_lf = ttk.LabelFrame(self.tab_config, text=" Conexão com o GLPI ", padding=12)
        conn_lf.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(conn_lf, text="URL do GLPI:").grid(row=0, column=0, sticky=tk.W, pady=6)
        self.url_var = tk.StringVar()
        ttk.Entry(conn_lf, textvariable=self.url_var, font=("Segoe UI", 10)).grid(row=0, column=1, sticky=tk.EW, padx=8, pady=6)
        
        ttk.Label(conn_lf, text="App Token:").grid(row=1, column=0, sticky=tk.W, pady=6)
        self.app_token_var = tk.StringVar()
        ttk.Entry(conn_lf, textvariable=self.app_token_var, show="*", font=("Segoe UI", 10)).grid(row=1, column=1, sticky=tk.EW, padx=8, pady=6)
        
        ttk.Label(conn_lf, text="User Token:").grid(row=2, column=0, sticky=tk.W, pady=6)
        self.user_token_var = tk.StringVar()
        ttk.Entry(conn_lf, textvariable=self.user_token_var, show="*", font=("Segoe UI", 10)).grid(row=2, column=1, sticky=tk.EW, padx=8, pady=6)
        
        self.verify_ssl_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(conn_lf, text="Verificar Certificado SSL", variable=self.verify_ssl_var).grid(row=3, column=1, sticky=tk.W, padx=8, pady=6)
        conn_lf.columnconfigure(1, weight=1)
        
        # Tipos de Ativos
        types_lf = ttk.LabelFrame(self.tab_config, text=" Tipos de Ativos a Sincronizar ", padding=12)
        types_lf.pack(fill=tk.X, pady=10)
        
        self.type_vars = {}
        common_types = {
            "Computer": "Computadores", "Monitor": "Monitores", "Printer": "Impressoras",
            "NetworkEquipment": "Equip. Rede", "Peripheral": "Periféricos", "Phone": "Telefones",
            "Unmanaged": "Não Gerenciados", "Outros": "Outros/Personalizados"
        }
        
        r, c = 0, 0
        for code, label in common_types.items():
            var = tk.BooleanVar(value=True)
            self.type_vars[code] = var
            ttk.Checkbutton(types_lf, text=label, variable=var).grid(row=r, column=c, sticky=tk.W, padx=15, pady=4)
            c += 1
            if c > 3:
                c, r = 0, r + 1
                
        # Histórico e Caminhos
        paths_lf = ttk.LabelFrame(self.tab_config, text=" Ficheiros e Diretórios ", padding=12)
        paths_lf.pack(fill=tk.X, pady=10)
        
        ttk.Label(paths_lf, text="Brasão (Logo PNG):").grid(row=0, column=0, sticky=tk.W, pady=6)
        self.brasao_var = tk.StringVar()
        ttk.Entry(paths_lf, textvariable=self.brasao_var, font=("Segoe UI", 10)).grid(row=0, column=1, sticky=tk.EW, padx=8, pady=6)
        ttk.Button(paths_lf, text="Procurar...", style="Secondary.TButton", command=lambda: self.brasao_var.set(filedialog.askopenfilename(filetypes=[("Imagens PNG", "*.png"), ("Todos os ficheiros", "*.*")]) or self.brasao_var.get())).grid(row=0, column=2, pady=6)
        
        ttk.Label(paths_lf, text="Pasta de Saída (PDF):").grid(row=1, column=0, sticky=tk.W, pady=6)
        self.output_var = tk.StringVar()
        ttk.Entry(paths_lf, textvariable=self.output_var, font=("Segoe UI", 10)).grid(row=1, column=1, sticky=tk.EW, padx=8, pady=6)
        ttk.Button(paths_lf, text="Procurar...", style="Secondary.TButton", command=lambda: self.output_var.set(filedialog.askdirectory() or self.output_var.get())).grid(row=1, column=2, pady=6)
        paths_lf.columnconfigure(1, weight=1)

        hist_frame = ttk.Frame(self.tab_config, padding=5)
        hist_frame.pack(fill=tk.X, pady=10)
        self.skip_printed_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(hist_frame, text="Ignorar ativos impressos anteriormente (Histórico)", variable=self.skip_printed_var).pack(side=tk.LEFT)
        ttk.Button(hist_frame, text="Limpar Histórico", command=self.clear_history, style="Secondary.TButton").pack(side=tk.RIGHT)

        # ==========================================
        # CONTEÚDO DA ABA 2: GERADOR DE ETIQUETAS
        # ==========================================
        top_bar = ttk.Frame(self.tab_generator)
        top_bar.pack(fill=tk.X, pady=(0, 10))
        
        self.btn_fetch = ttk.Button(top_bar, text="🔄 BUSCAR ATIVOS DO GLPI", style="Primary.TButton", command=self.start_fetch_thread)
        self.btn_fetch.pack(side=tk.LEFT, padx=(0, 10))
        
        ttk.Label(top_bar, text="🔍 Filtrar:").pack(side=tk.LEFT, padx=5)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self.filter_treeview)
        self.search_entry = ttk.Entry(top_bar, textvariable=self.search_var, width=25, font=("Segoe UI", 10))
        self.search_entry.pack(side=tk.LEFT, padx=5)
        
        # Tabela (Treeview) de Ativos
        table_frame = ttk.Frame(self.tab_generator)
        table_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        cols = ("check", "id", "name", "type", "otherserial", "serial", "location")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
        
        self.tree.heading("check", text="✔")
        self.tree.heading("id", text="ID")
        self.tree.heading("name", text="Nome do Ativo")
        self.tree.heading("type", text="Tipo")
        self.tree.heading("otherserial", text="Património")
        self.tree.heading("serial", text="Nº de Série")
        self.tree.heading("location", text="Localização")
        
        self.tree.column("check", width=40, anchor=tk.CENTER, minwidth=40)
        self.tree.column("id", width=60, anchor=tk.CENTER, minwidth=50)
        self.tree.column("name", width=180, anchor=tk.W, minwidth=100)
        self.tree.column("type", width=110, anchor=tk.W, minwidth=80)
        self.tree.column("otherserial", width=100, anchor=tk.W, minwidth=80)
        self.tree.column("serial", width=110, anchor=tk.W, minwidth=80)
        self.tree.column("location", width=150, anchor=tk.W, minwidth=100)
        
        scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.tree.bind("<ButtonRelease-1>", self.on_table_click)
        self.tree.bind("<space>", lambda e: self.toggle_selected_row())
        
        # Botões Rápidos de Seleção
        sel_bar = ttk.Frame(self.tab_generator)
        sel_bar.pack(fill=tk.X, pady=5)
        
        ttk.Button(sel_bar, text="Selecionar Tudo", style="Secondary.TButton", command=self.select_all_rows).pack(side=tk.LEFT, padx=2)
        ttk.Button(sel_bar, text="Desmarcar Tudo", style="Secondary.TButton", command=self.deselect_all_rows).pack(side=tk.LEFT, padx=2)
        ttk.Button(sel_bar, text="Inverter Seleção", style="Secondary.TButton", command=self.invert_rows_selection).pack(side=tk.LEFT, padx=2)
        
        self.lbl_counter = ttk.Label(sel_bar, text="Selecionados: 0 / Total: 0", font=("Segoe UI", 9, "bold"))
        self.lbl_counter.pack(side=tk.RIGHT, padx=5)

        # Botão Gerar PDF
        self.btn_pdf = ttk.Button(self.tab_generator, text="🖨️ GERAR PDF COM ETIQUETAS SELECIONADAS", style="Primary.TButton", command=self.start_pdf_thread)
        self.btn_pdf.pack(fill=tk.X, pady=10)
        self.btn_pdf.config(state=tk.DISABLED)
        
        # ==========================================
        # ÁREA COMUM: PROGRESSO E LOGS
        # ==========================================
        bottom_frame = ttk.Frame(self.root, padding="10")
        bottom_frame.pack(fill=tk.X, side=tk.BOTTOM)
        
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(bottom_frame, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(fill=tk.X, pady=2)
        
        self.status_var = tk.StringVar(value="Pronto")
        ttk.Label(bottom_frame, textvariable=self.status_var, font=("Segoe UI", 9, "bold"), foreground="#2563EB").pack(anchor=tk.W)
        
        self.log_text = scrolledtext.ScrolledText(bottom_frame, height=6, font=("Consolas", 9), background="#0F172A", foreground="#38BDF8")
        self.log_text.pack(fill=tk.X, pady=5)

    def log(self, message):
        self.log_text.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] {message}\n")
        self.log_text.see(tk.END)
        self.root.update_idletasks()

    def update_progress(self, current, total, message):
        self.root.after(0, lambda: self._safe_update_progress(current, total, message))

    def _safe_update_progress(self, current, total, message):
        self.progress_var.set((current / total) * 100 if total > 0 else 0)
        self.status_var.set(message)
        if current % max(1, total // 10) == 0 or current == total: 
            self.log(message)

    def load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    cfg = json.load(f)
                    self.url_var.set(cfg.get("glpi_url", ""))
                    self.app_token_var.set(cfg.get("app_token", ""))
                    self.user_token_var.set(cfg.get("user_token", ""))
                    self.brasao_var.set(cfg.get("brasao_path", ""))
                    self.output_var.set(cfg.get("output_dir", ""))
                    self.verify_ssl_var.set(cfg.get("verify_ssl", True))
            except: pass

    def save_config(self):
        try:
            with open(self.config_file, 'w') as f:
                json.dump({
                    "glpi_url": self.url_var.get(), 
                    "app_token": self.app_token_var.get(), 
                    "user_token": self.user_token_var.get(), 
                    "brasao_path": self.brasao_var.get(), 
                    "output_dir": self.output_var.get(), 
                    "verify_ssl": self.verify_ssl_var.get()
                }, f)
        except: pass

    def load_history(self):
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, 'r') as f: return json.load(f)
            except: pass
        return {}

    def save_history(self, history):
        try:
            with open(self.history_file, 'w') as f: json.dump(history, f)
        except: pass

    def clear_history(self):
        if messagebox.askyesno("Confirmar", "Deseja limpar o histórico? Todos os ativos voltarão a ser exibidos mesmo que já tenham sido impressos."):
            if os.path.exists(self.history_file): 
                os.remove(self.history_file)
            self.log("Histórico de etiquetas impressas limpo.")
            messagebox.showinfo("Sucesso", "Histórico limpo!")

    # ==========================================
    # GERENCIAMENTO DE THREADS (Evita congelamento)
    # ==========================================
    def start_fetch_thread(self):
        self.save_config()
        if not all([self.url_var.get(), self.app_token_var.get(), self.user_token_var.get()]):
            messagebox.showerror("Erro", "Preencha a URL do GLPI e os Tokens na aba Configurações!")
            return
        
        self.btn_fetch.config(state=tk.DISABLED)
        self.btn_pdf.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.all_downloaded_assets.clear()
        
        t = threading.Thread(target=self._threaded_fetch_assets, daemon=True)
        t.start()

    def _threaded_fetch_assets(self):
        self.log("Iniciando comunicação com GLPI em segundo plano...")
        try:
            success, msg = self.generator.init_session(
                self.url_var.get(), 
                self.app_token_var.get(), 
                self.user_token_var.get(), 
                self.verify_ssl_var.get()
            )
            if not success:
                self.root.after(0, lambda: messagebox.showerror("Erro de Login", msg))
                self.root.after(0, self._on_fetch_finished)
                return
            
            chosen_types = [k for k, v in self.type_vars.items() if v.get() and k != "Outros"]
            include_others = self.type_vars["Outros"].get()
            history = self.load_history()
            
            assets = self.generator.get_assets(
                chosen_types=chosen_types,
                include_others=include_others,
                skip_printed=self.skip_printed_var.get(),
                history=history,
                progress_callback=self.update_progress
            )
            
            self.all_downloaded_assets = assets
            self.root.after(0, lambda: self.populate_table(assets))
            self.log(f"Busca finalizada. Encontrados {len(assets)} ativos.")
            
        except Exception as e:
            self.log(f"Erro na busca: {str(e)}")
            self.root.after(0, lambda: messagebox.showerror("Erro Crítico", str(e)))
        finally:
            self.root.after(0, self._on_fetch_finished)

    def _on_fetch_finished(self):
        self.btn_fetch.config(state=tk.NORMAL)
        if self.tree.get_children():
            self.btn_pdf.config(state=tk.NORMAL)
        self.status_var.set("Pronto")
        self.progress_var.set(0)

    def start_pdf_thread(self):
        selected_assets = self.get_selected_assets()
        if not selected_assets:
            messagebox.showwarning("Aviso", "Por favor, marque pelo menos um ativo na tabela para imprimir!")
            return
        
        if not self.output_var.get() or not os.path.exists(self.output_var.get()):
            messagebox.showerror("Erro", "Defina uma Pasta de Saída válida na aba Configurações!")
            return
            
        self.btn_fetch.config(state=tk.DISABLED)
        self.btn_pdf.config(state=tk.DISABLED)
        
        t = threading.Thread(target=self._threaded_generate_pdf, args=(selected_assets,), daemon=True)
        t.start()

    def _threaded_generate_pdf(self, selected_assets):
        self.log(f"Iniciando geração de PDF para {len(selected_assets)} ativos...")
        try:
            self.generator.config["brasao_path"] = self.brasao_var.get()
            out_path = os.path.join(self.output_var.get(), f"Etiquetas_GLPI_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
            
            self.generator.generate_pdf(selected_assets, out_path, self.update_progress)
            
            history = self.load_history()
            for a in selected_assets:
                history[f"{a['itemtype']}_{a['id']}"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.save_history(history)
            
            self.generator.close_session()
            self.log(f"Ficheiro PDF gerado com sucesso em: {out_path}")
            
            self.root.after(0, lambda: self._open_pdf(out_path))
            
        except Exception as e:
            self.log(f"Erro ao gerar PDF: {str(e)}")
            self.root.after(0, lambda: messagebox.showerror("Erro no PDF", str(e)))
        finally:
            self.root.after(0, self._on_pdf_finished)

    def _on_pdf_finished(self):
        self.btn_fetch.config(state=tk.NORMAL)
        self.btn_pdf.config(state=tk.NORMAL)
        self.status_var.set("Pronto")
        self.progress_var.set(0)

    def _open_pdf(self, path):
        messagebox.showinfo("Sucesso", f"PDF gerado com sucesso!\n\nSalvo em: {path}")
        try:
            if sys.platform == 'win32': os.startfile(path)
            elif sys.platform == 'darwin': os.system(f'open "{path}"')
            else: os.system(f'xdg-open "{path}"')
        except Exception as e:
            self.log(f"Não foi possível abrir o PDF automaticamente: {str(e)}")

    # ==========================================
    # MANIPULAÇÃO DA TABELA (TREEVIEW)
    # ==========================================
    def populate_table(self, assets):
        self.tree.delete(*self.tree.get_children())
        for asset in assets:
            self.tree.insert("", tk.END, values=(
                "☑",  
                asset["id"],
                asset["name"],
                asset["type_label"],
                asset["otherserial"],
                asset["serial"],
                asset["location_name"] or "N/A"
            ))
        self.update_counter()
        self.notebook.select(self.tab_generator)

    def filter_treeview(self, *args):
        query = self.search_var.get().lower().strip()
        self.tree.delete(*self.tree.get_children())
        
        for asset in self.all_downloaded_assets:
            match = (
                query in str(asset["id"]).lower() or
                query in str(asset["name"]).lower() or
                query in str(asset["type_label"]).lower() or
                query in str(asset["otherserial"]).lower() or
                query in str(asset["serial"]).lower() or
                query in str(asset["location_name"]).lower()
            )
            if query == "" or match:
                self.tree.insert("", tk.END, values=(
                    "☑",  
                    asset["id"],
                    asset["name"],
                    asset["type_label"],
                    asset["otherserial"],
                    asset["serial"],
                    asset["location_name"] or "N/A"
                ))
        self.update_counter()

    def on_table_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        if region == "cell":
            column = self.tree.identify_column(event.x)
            if column == "#1":  
                self.toggle_selected_row()

    def toggle_selected_row(self):
        item_id = self.tree.focus()
        if not item_id: return
        values = list(self.tree.item(item_id, "values"))
        values[0] = "☑" if values[0] == "☐" else "☐"
        self.tree.item(item_id, values=values)
        self.update_counter()

    def select_all_rows(self):
        for item in self.tree.get_children():
            values = list(self.tree.item(item, "values"))
            values[0] = "☑"
            self.tree.item(item, values=values)
        self.update_counter()

    def deselect_all_rows(self):
        for item in self.tree.get_children():
            values = list(self.tree.item(item, "values"))
            values[0] = "☐"
            self.tree.item(item, values=values)
        self.update_counter()

    def invert_rows_selection(self):
        for item in self.tree.get_children():
            values = list(self.tree.item(item, "values"))
            values[0] = "☑" if values[0] == "☐" else "☐"
            self.tree.item(item, values=values)
        self.update_counter()

    def update_counter(self):
        total = len(self.tree.get_children())
        selected = 0
        for item in self.tree.get_children():
            if self.tree.item(item, "values")[0] == "☑":
                selected += 1
        self.lbl_counter.config(text=f"Selecionados: {selected} / Total: {total}")

    def get_selected_assets(self):
        selected_ids = []
        for item in self.tree.get_children():
            vals = self.tree.item(item, "values")
            if vals[0] == "☑":
                selected_ids.append((str(vals[1]), str(vals[3]))) 
                
        selected_assets = []
        for asset in self.all_downloaded_assets:
            for sid, s_label in selected_ids:
                if str(asset["id"]) == sid and asset["type_label"] == s_label:
                    selected_assets.append(asset)
                    break
        return selected_assets

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = GLPIQRApp()
    app.run()
'''

def main():
    print("=" * 65)
    print("      CORRETOR & COMPILADOR AUTOMÁTICO - GLPI QR GENERATOR")
    print("=" * 65)
    
    # 1. Substituir/Criar glpi_qr_generator.py com o código correto
    print("[1/4] Gravando código correto v3.0 em 'glpi_qr_generator.py'...")
    try:
        with open("glpi_qr_generator.py", "w", encoding="utf-8") as f:
            f.write(CODIGO_CORRETO)
        print(" -> Código gravado com SUCESSO!")
    except Exception as e:
        print(f" -> ERRO ao gravar arquivo: {e}")
        return

    # 2. Instalar dependências necessárias
    print("\n[2/4] Instalando dependências necessárias pelo pip...")
    libs = ["requests", "reportlab", "qrcode[pil]", "Pillow", "pyinstaller"]
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install"] + libs + ["--upgrade"])
        print(" -> Dependências instaladas com SUCESSO!")
    except subprocess.CalledProcessError as e:
        print(f" -> AVISO ao rodar pip: {e}. O processo continuará.")

    # 3. Limpar cache de compilações antigas do PyInstaller
    print("\n[3/4] Removendo pastas antigas de compilação...")
    for pasta in ["build", "dist"]:
        if os.path.exists(pasta):
            print(f" -> Removendo pasta temporária '{pasta}'...")
            try:
                import shutil
                shutil.rmtree(pasta)
            except Exception as e:
                print(f" -> Erro ao remover '{pasta}': {e}")
    if os.path.exists("Gerador_Etiquetas_GLPI.spec"):
        try:
            os.remove("Gerador_Etiquetas_GLPI.spec")
            print(" -> Arquivo .spec antigo removido.")
        except Exception as e:
            print(f" -> Erro ao remover .spec: {e}")

    # 4. Compilar com o PyInstaller
    print("\n[4/4] Compilando executável com o PyInstaller (Aguarde)...")
    try:
        cmd = [
            "pyinstaller",
            "--clean",
            "--onefile",
            "--noconsole",
            "--name=Gerador_Etiquetas_GLPI",
            "glpi_qr_generator.py"
        ]
        subprocess.check_call(cmd)
        print("\n" + "=" * 65)
        print("✨ COMPILAÇÃO CONCLUÍDA COM SUCESSO! ✨")
        print("O seu novo executável correto e sem erros está em:")
        print(f"   --> {os.path.abspath('dist/Gerador_Etiquetas_GLPI.exe')}")
        print("=" * 65)
    except subprocess.CalledProcessError as e:
        print(f"\n❌ ERRO durante a compilação do PyInstaller: {e}")
        print("Certifique-se de que o Python e o PyInstaller estão corretamente configurados.")

if __name__ == "__main__":
    main()