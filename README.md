# 🏷️ Gerador de Etiquetas QR Code para GLPI v3.0

Uma ferramenta profissional desenvolvida em Python com interface gráfica para a geração de etiquetas adesivas com códigos QR (QR Code) para ativos cadastrados no GLPI.

---

## ✨ Funcionalidades

- **Interface Gráfica Nativa**: Construída em Tkinter (altamente compatível e leve).
- **Processamento Assíncrono (Threading)**: A busca de dados e a geração de PDFs ocorrem em segundo plano, garantindo que a interface nunca congele.
- **Geração Vetorial Nativa**: As etiquetas são geradas matematicamente usando o `ReportLab`. O PDF gerado é extremamente leve, limpo e com alta definição para qualquer impressora térmica (Zebra, Argox, etc.).
- **Segurança de Credenciais**: Armazenamento local das configurações de forma isolada do repositório de código, prevenindo vazamentos acidentais de tokens.

---

## 🚀 Como Executar o Projeto

### Pré-requisitos
- Ter o Python 3.8 ou superior instalado.

### 1. Instalação de Dependências
```bash
pip install -r requirements.txt
