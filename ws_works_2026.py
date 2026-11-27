import sys
import json
import math
import numpy as np
import cadquery as cq
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QSplitter,
    QFileDialog, QMessageBox, QLabel, QFrame, QDoubleSpinBox, QSpinBox,
    QPushButton, QStackedWidget, QFormLayout, QStyle, QStatusBar, QInputDialog
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction

class WSWorks2026(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WS Works 2026 v3.0 - [Peça1.wsprt *]")
        self.resize(1460, 880)

        # Estado Peça 3D Paramétrica
        self.current_solid = None
        self.historico_operacoes = []
        self.modo_montagem = False
        self.componentes_montagem = []  # Lista de dicts: {nome, caminho, x, y, z, rx, ry, rz, solid}
        self.comp_selecionado_idx = -1

        # Estado Esboço 2D
        self.modo_esboco = False
        self.plano_ativo = "XY"
        self.altura_topo = 0.0
        self.ferramenta_esboco = None
        self.pontos_clique = []
        self.entidades_esboco = []
        self.operacao_atual = None

        self._setup_menubar()
        self._setup_ui()
        self._setup_statusbar()
        self._configurar_mouse_3d()
        self.limpar_projeto()

    def _setup_menubar(self):
        menubar = self.menuBar()
        menu_arquivo = menubar.addMenu("Arquivo")

        act_novo_peca = QAction("Nova Peça (.wsprt)", self)
        act_novo_peca.triggered.connect(self.limpar_projeto)

        act_nova_mont = QAction("Nova Montagem (.wsasm)", self)
        act_nova_mont.triggered.connect(self.iniciar_modo_montagem)

        act_abrir = QAction("Abrir Projeto (.wsprt / .wsasm)...", self)
        act_abrir.triggered.connect(self.abrir_projeto_nativo)

        act_salvar = QAction("Salvar Projeto (.wsprt / .wsasm)...", self)
        act_salvar.triggered.connect(self.salvar_projeto_nativo)

        act_importar = QAction("Importar Peça (.STEP / .STP)...", self)
        act_importar.triggered.connect(self.importar_step)

        act_exportar = QAction("Exportar para SolidWorks (.STEP / .STL)...", self)
        act_exportar.triggered.connect(self.exportar_step)

        menu_arquivo.addAction(act_novo_peca)
        menu_arquivo.addAction(act_nova_mont)
        menu_arquivo.addSeparator()
        menu_arquivo.addAction(act_abrir)
        menu_arquivo.addAction(act_salvar)
        menu_arquivo.addSeparator()
        menu_arquivo.addAction(act_importar)
        menu_arquivo.addAction(act_exportar)

        menubar.addMenu("Editar")
        menubar.addMenu("Exibir")
        menubar.addMenu("Inserir")
        menubar.addMenu("Ferramentas")

    def _criar_botao_sw(self, texto, icone_std, callback=None):
        btn = QToolButton()
        btn.setText(texto)
        btn.setIcon(self.style().standardIcon(icone_std))
        btn.setIconSize(QSize(26, 26))
        btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        btn.setMinimumWidth(84)
        btn.setMinimumHeight(72)
        if callback:
            btn.clicked.connect(callback)
        return btn

    def _separador_vertical(self):
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFrameShadow(QFrame.Sunken)
        return line

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(2, 2, 2, 2)
        main_layout.setSpacing(2)

        # 1. COMMAND MANAGER
        self.ribbon = QTabWidget()
        self.ribbon.setMaximumHeight(115)

        # --- ABA ESBOÇO ---
        tab_esboco = QWidget()
        lay_esb = QHBoxLayout(tab_esboco)
        lay_esb.setContentsMargins(4, 2, 4, 2)
        lay_esb.addWidget(self._criar_botao_sw("Abrir/Sair\nEsboço 2D", QStyle.SP_FileIcon, self.alternar_modo_esboco))
        lay_esb.addWidget(self._criar_botao_sw("Esboçar no\nTopo da Peça", QStyle.SP_ArrowUp, self.esbocar_no_topo))
        lay_esb.addWidget(self._criar_botao_sw("Dimensão\nInteligente", QStyle.SP_FileDialogInfoView, self.aplicar_dimensao_inteligente))
        lay_esb.addWidget(self._separador_vertical())
        lay_esb.addWidget(self._criar_botao_sw("Linha\n(Polilinha)", QStyle.SP_ArrowForward, lambda: self.selecionar_ferramenta_desenho("linha")))
        lay_esb.addWidget(self._criar_botao_sw("Retângulo\nde Canto", QStyle.SP_DesktopIcon, lambda: self.selecionar_ferramenta_desenho("retangulo")))
        lay_esb.addWidget(self._criar_botao_sw("Círculo", QStyle.SP_DriveDVDIcon, lambda: self.selecionar_ferramenta_desenho("circulo")))
        lay_esb.addWidget(self._criar_botao_sw("Polígono\n(Sextavado)", QStyle.SP_ComputerIcon, self.adicionar_poligono))
        lay_esb.addWidget(self._separador_vertical())
        lay_esb.addWidget(self._criar_botao_sw("Fechar Perfil\n(Linha)", QStyle.SP_DialogOkButton, self.fechar_polilinha))
        lay_esb.addWidget(self._criar_botao_sw("Limpar\nEsboço", QStyle.SP_TrashIcon, self.limpar_esboco_atual))
        lay_esb.addStretch()

        # --- ABA RECURSOS ---
        tab_recursos = QWidget()
        lay_rec = QHBoxLayout(tab_recursos)
        lay_rec.setContentsMargins(4, 2, 4, 2)
        lay_rec.addWidget(self._criar_botao_sw("Ressalto/Base\nExtrudado", QStyle.SP_FileDialogNewFolder, lambda: self.abrir_property_manager("extrusao")))
        lay_rec.addWidget(self._criar_botao_sw("Ressalto\nRevolucionado", QStyle.SP_BrowserReload, lambda: self.abrir_property_manager("revolucao")))
        lay_rec.addWidget(self._separador_vertical())
        lay_rec.addWidget(self._criar_botao_sw("Corte\nExtrudado", QStyle.SP_DialogDiscardButton, lambda: self.abrir_property_manager("corte")))
        lay_rec.addWidget(self._criar_botao_sw("Assistente\nde Furação", QStyle.SP_DialogHelpButton, lambda: self.abrir_property_manager("furo_rapido")))
        lay_rec.addWidget(self._separador_vertical())
        lay_rec.addWidget(self._criar_botao_sw("Filete\n(Raio)", QStyle.SP_DialogApplyButton, lambda: self.abrir_property_manager("filete")))
        lay_rec.addWidget(self._criar_botao_sw("Chanfro", QStyle.SP_ArrowDown, lambda: self.abrir_property_manager("chanfro")))
        lay_rec.addWidget(self._criar_botao_sw("Casca\n(Oco)", QStyle.SP_DriveHDIcon, lambda: self.abrir_property_manager("casca")))
        lay_rec.addWidget(self._separador_vertical())
        lay_rec.addWidget(self._criar_botao_sw("Padrão\nLinear (X)", QStyle.SP_FileDialogListView, lambda: self.abrir_property_manager("padrao_linear")))
        lay_rec.addWidget(self._criar_botao_sw("Espelhar\nCorpo (YZ)", QStyle.SP_FileDialogDetailedView, self.aplicar_espelho))
        lay_rec.addStretch()

        # --- ABA MONTAGEM (.WSASM) ---
        tab_montagem = QWidget()
        lay_mont = QHBoxLayout(tab_montagem)
        lay_mont.setContentsMargins(4, 2, 4, 2)
        lay_mont.addWidget(self._criar_botao_sw("Modo\nMontagem", QStyle.SP_DirOpenIcon, self.iniciar_modo_montagem))
        lay_mont.addWidget(self._criar_botao_sw("Inserir Peça\n(.STEP)", QStyle.SP_FileDialogNewFolder, self.inserir_componente_montagem))
        lay_mont.addWidget(self._criar_botao_sw("Posicionar\nComponente", QStyle.SP_DialogYesButton, self.abrir_painel_posicao_montagem))
        lay_mont.addWidget(self._criar_botao_sw("Salvar Montagem\n(.WSASM)", QStyle.SP_DialogSaveButton, self.salvar_projeto_nativo))
        lay_mont.addStretch()

        # --- ABA AVALIAR ---
        tab_aval = QWidget()
        lay_aval = QHBoxLayout(tab_aval)
        lay_aval.addWidget(self._criar_botao_sw("Propriedades\nde Massa", QStyle.SP_DriveHDIcon, self.mostrar_propriedades_massa))
        lay_aval.addWidget(self._criar_botao_sw("Salvar Projeto\n(.WSPRT)", QStyle.SP_DialogSaveButton, self.salvar_projeto_nativo))
        lay_aval.addWidget(self._criar_botao_sw("Exportar\n.STEP", QStyle.SP_DialogApplyButton, self.exportar_step))
        lay_aval.addStretch()

        self.ribbon.addTab(tab_esboco, "Esboço")
        self.ribbon.addTab(tab_recursos, "Recursos")
        self.ribbon.addTab(tab_montagem, "Montagem")
        self.ribbon.addTab(tab_aval, "Avaliar")
        main_layout.addWidget(self.ribbon)

        # 2. ÁREA PRINCIPAL
        splitter = QSplitter(Qt.Horizontal)

        self.left_stack = QStackedWidget()
        self.left_stack.setMaximumWidth(310)
        self.left_stack.setMinimumWidth(260)

        # Página 0: FeatureManager Design Tree
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("FeatureManager (Duplo clique edita)")
        self.tree.itemClicked.connect(self.ao_clicar_arvore)
        self.tree.itemDoubleClicked.connect(self.editar_item_arvore)
        self.left_stack.addWidget(self.tree)

        # Página 1: PropertyManager (Operações de Peça)
        self.prop_widget = QWidget()
        prop_layout = QVBoxLayout(self.prop_widget)
        self.prop_title = QLabel("<b>Propriedades</b>")
        self.prop_title.setStyleSheet("background-color: #2B579A; color: white; padding: 6px;")
        prop_layout.addWidget(self.prop_title)

        btn_bar_pm = QHBoxLayout()
        btn_ok = QPushButton("✔ Confirmar")
        btn_ok.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold; padding: 5px;")
        btn_ok.clicked.connect(self.confirmar_operacao)
        btn_cancel = QPushButton("✖ Cancelar")
        btn_cancel.clicked.connect(lambda: self.left_stack.setCurrentIndex(0))
        btn_bar_pm.addWidget(btn_ok)
        btn_bar_pm.addWidget(btn_cancel)
        prop_layout.addLayout(btn_bar_pm)

        form = QFormLayout()
        self.spin_dim1 = QDoubleSpinBox()
        self.spin_dim1.setRange(0.1, 5000.0)
        self.spin_dim1.setValue(20.0)
        self.spin_dim1.setSuffix(" mm")
        self.lbl_d1 = QLabel("Valor:")

        self.spin_qtd = QSpinBox()
