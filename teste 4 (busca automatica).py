import sys
import sqlite3
import os
from PyQt6.QtCore import Qt, QUrl, QTimer, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLineEdit, QPushButton, QLabel, QTextEdit, QProgressBar, QMessageBox
)
from PyQt6.QtWebEngineWidgets import QWebEngineView

# --- GERENCIADOR DE BANCO DE DADOS ---
class DatabaseHandler:
    def __init__(self, db_name="dados_portaria.db"):
        self.conn = sqlite3.connect(db_name)
        self.cursor = self.conn.cursor()
        self.criar_tabela()

    def criar_tabela(self):
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS visitas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                texto TEXT,
                url TEXT,
                pagina INTEGER,
                hash_unico TEXT UNIQUE
            )
        ''')
        self.conn.commit()

    def salvar_dados(self, dados, pagina):
        # Limpa dados da página atual para evitar duplicatas ao atualizar
        self.cursor.execute("DELETE FROM visitas WHERE pagina = ?", (pagina,))
        
        count = 0
        for item in dados:
            try:
                hash_unico = f"{pagina}_{item['texto']}"
                self.cursor.execute('''
                    INSERT INTO visitas (texto, url, pagina, hash_unico) 
                    VALUES (?, ?, ?, ?)
                ''', (item['texto'], item['url'], pagina, hash_unico))
                count += 1
            except sqlite3.IntegrityError:
                continue
        self.conn.commit()
        return count

    def buscar(self, termo):
        # Busca parcial e ordena do mais recente (maior ID) para o antigo
        self.cursor.execute("SELECT texto, url, pagina FROM visitas WHERE texto LIKE ? ORDER BY id DESC LIMIT 100", (f"%{termo}%",))
        return self.cursor.fetchall()

    def get_ultima_pagina(self):
        self.cursor.execute("SELECT MAX(pagina) FROM visitas")
        res = self.cursor.fetchone()
        return res[0] if res[0] else 0

# --- INTERFACE PRINCIPAL ---
class SmartPortariaSystem(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Portaria Global - Monitoramento Agressivo")
        self.resize(550, 750)
        
        self.db = DatabaseHandler()
        
        self.modo_operacao = "PARADO" 
        self.pagina_atual = 1
        self.tentativas_vazias = 0 # Contador para insistir no fim da lista
        
        # --- NAVEGADOR INVISÍVEL ---
        self.browser = QWebEngineView()
        self.browser.setVisible(False) 
        self.browser.loadFinished.connect(self.processar_carga_pagina)
        
        # Timer Rápido (10 segundos)
        self.timer_auto = QTimer()
        self.timer_auto.timeout.connect(self.iniciar_ciclo_monitoramento)
        self.timer_auto.start(10000) 

        self.setup_ui()

    def setup_ui(self):
        self.central = QWidget()
        self.setCentralWidget(self.central)
        lat = QVBoxLayout(self.central)

        # Cabeçalho
        lat.addWidget(QLabel("<h2>🔍 BUSCA DE VISITANTES</h2>"))
        
        # Campo de Busca
        self.input_busca = QLineEdit()
        self.input_busca.setPlaceholderText("Digite nome, placa, RG ou Unidade...")
        self.input_busca.setStyleSheet("""
            QLineEdit {
                padding: 12px; 
                font-size: 15px; 
                border: 2px solid #10b981; 
                border-radius: 6px;
                background-color: #f0fdf4;
            }
            QLineEdit:focus {
                border-color: #059669;
            }
        """)
        self.input_busca.textChanged.connect(self.realizar_busca_local)
        lat.addWidget(self.input_busca)

        self.lbl_info = QLabel("Sistema varrendo novas páginas a cada 10s.")
        self.lbl_info.setStyleSheet("color: #64748b; font-size: 11px;")
        lat.addWidget(self.lbl_info)

        # Área de Resultados
        self.txt_res = QTextEdit()
        self.txt_res.setReadOnly(True)
        self.txt_res.setStyleSheet("""
            QTextEdit {
                background: #f8fafc; 
                color: #334155; 
                font-family: 'Segoe UI', sans-serif; 
                font-size: 13px; 
                border: 1px solid #cbd5e1;
                border-radius: 4px;
            }
        """)
        lat.addWidget(self.txt_res)

        # Controles
        lat.addWidget(QLabel("<hr>"))
        btn_layout = QHBoxLayout()
        
        self.btn_full = QPushButton("Recarregar Tudo (Reset)")
        self.btn_full.clicked.connect(self.iniciar_indexacao_total)
        self.btn_full.setStyleSheet("background: #ef4444; color: white; padding: 8px; border-radius: 4px;")
        btn_layout.addWidget(self.btn_full)

        self.btn_check = QPushButton("Forçar Verificação Agora")
        self.btn_check.clicked.connect(self.iniciar_ciclo_monitoramento)
        self.btn_check.setStyleSheet("background: #3b82f6; color: white; padding: 8px; border-radius: 4px;")
        btn_layout.addWidget(self.btn_check)
        
        lat.addLayout(btn_layout)

        self.lbl_status = QLabel("Status: Pronto.")
        self.lbl_status.setStyleSheet("font-weight: bold; color: #4f46e5;")
        lat.addWidget(self.lbl_status)
        
        self.progresso = QProgressBar()
        self.progresso.setTextVisible(False)
        self.progresso.setStyleSheet("QProgressBar::chunk { background-color: #10b981; }")
        lat.addWidget(self.progresso)

    # --- LÓGICA DE BUSCA ---
    def realizar_busca_local(self):
        termo = self.input_busca.text().strip()
        if not termo:
            self.txt_res.clear()
            return

        resultados = self.db.buscar(termo)
        self.lbl_info.setText(f"Encontrados: {len(resultados)} registros para '{termo}'.")
        
        html = ""
        if not resultados:
            html = "<p style='color:red'>Nenhum registro encontrado.</p>"
        
        for texto, url, pag in resultados:
            # Highlight
            texto_formatado = texto.replace(termo, f"<span style='background-color: #fde047; font-weight:bold'>{termo}</span>")
            html += f"""
            <div style='margin-bottom: 8px; border-bottom: 1px solid #e2e8f0; padding: 8px; background: white;'>
                <span style='color: #64748b; font-size: 10px;'>PÁGINA {pag}</span><br>
                {texto_formatado}<br>
                <a href='{url}' style='color: #2563eb; text-decoration: none; font-weight: bold;'>🔗 ABRIR DETALHES</a>
            </div>
            """
        self.txt_res.setHtml(html)

    # --- LÓGICA DE MONITORAMENTO ---
    def iniciar_indexacao_total(self):
        if QMessageBox.question(self, "Resetar?", "Apagar tudo e re-escanear?") == QMessageBox.StandardButton.No:
            return
        self.modo_operacao = "INDEXACAO_TOTAL"
        self.pagina_atual = 1
        self.lbl_status.setText("♻️ Iniciando varredura completa...")
        self.carregar_pagina()

    def iniciar_ciclo_monitoramento(self):
        if self.modo_operacao != "PARADO": return

        # Estratégia: Começa da última página conhecida
        ultima = self.db.get_ultima_pagina()
        if ultima == 0: 
            self.lbl_status.setText("⚠️ Banco vazio. Clique em 'Recarregar Tudo'.")
            return

        self.modo_operacao = "MONITORAMENTO"
        self.pagina_atual = ultima 
        self.tentativas_vazias = 0
        self.lbl_status.setText(f"📡 Monitorando novidades (Início: Pág {self.pagina_atual})...")
        self.progresso.setRange(0, 0) # Modo "ocupado"
        self.carregar_pagina()

    def carregar_pagina(self):
        url = f"https://portaria-global.governarti.com.br/visitas/?&page={self.pagina_atual}"
        self.browser.setUrl(QUrl(url))

    def processar_carga_pagina(self, ok):
        if not ok or self.modo_operacao == "PARADO": return
        
        # JS Ajustado: Pega QUALQUER linha que tenha texto, para não perder itens solitários
        script = """
        (function() {
            let dados = [];
            let linhas = document.querySelectorAll('tr');
            linhas.forEach(linha => {
                // Se tiver link e algum texto (mesmo curto), pega.
                let link = linha.querySelector('a');
                if (link && linha.innerText.trim().length > 0) {
                    dados.push({
                        texto: linha.innerText.trim(),
                        url: link.href
                    });
                }
            });
            return dados;
        })();
        """
        self.browser.page().runJavaScript(script, self.analisar_dados)

    def analisar_dados(self, dados):
        # Se dados for None, trata como lista vazia
        if dados is None: dados = []

        # Salva o que encontrou
        novos = self.db.salvar_dados(dados, self.pagina_atual)
        
        # Feedback
        self.lbl_status.setText(f"Pág {self.pagina_atual}: {len(dados)} itens lidos ({novos} novos).")
        
        # Lógica de Decisão: CONTINUAR OU PARAR?
        deve_continuar = False

        if self.modo_operacao == "INDEXACAO_TOTAL":
            # Na indexação total, se achou algo, vai para a próxima
            if len(dados) > 0:
                deve_continuar = True
            else:
                # Se vazio, confirma 2x antes de parar (para evitar falha de carregamento)
                self.tentativas_vazias += 1
                if self.tentativas_vazias < 2:
                    deve_continuar = True

        elif self.modo_operacao == "MONITORAMENTO":
            # No monitoramento, somos "teimosos".
            # Se a página atual tem itens, assumimos que PODE haver uma próxima página nova criada agora.
            if len(dados) > 0:
                deve_continuar = True
                self.tentativas_vazias = 0
            else:
                # Se a página veio vazia, incrementamos erro. 
                # Se for a primeira vez vazia, tentamos mais uma vez (pode ser delay do site)
                self.tentativas_vazias += 1
                if self.tentativas_vazias < 2:
                    # Tenta a mesma página ou próxima? 
                    # Se vazia, paramos.
                    deve_continuar = False

        if deve_continuar:
            self.pagina_atual += 1
            # Delay curto (500ms) para não sobrecarregar
            QTimer.singleShot(500, self.carregar_pagina)
        else:
            self.finalizar()

    def finalizar(self):
        self.modo_operacao = "PARADO"
        self.lbl_status.setText(f"✅ Varredura concluída. Última pág: {self.pagina_atual}")
        self.progresso.setRange(0, 100)
        self.progresso.setValue(100)
        
        # Atualiza a busca se o usuário já digitou algo
        if self.input_busca.text():
            self.realizar_busca_local()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = SmartPortariaSystem()
    win.show()
    sys.exit(app.exec())