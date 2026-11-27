import sys
import math
import numpy as np
import cadquery as cq
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QSplitter,
    QFileDialog, QMessageBox, QLabel, QFrame, QDoubleSpinBox, QPushButton,
    QStackedWidget, QFormLayout, QStyle, QStatusBar, QInputDialog
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction

class WSWorks2026(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WS Works 2026 - [Peça1 *]")
        self.resize(1440, 860)
        
        # Estado do Modelo 3D e Esboço
        self.current_solid = None
        self.feature_count = {"Esboço": 0, "Ressalto": 0, "Corte": 0, "Filete": 0, "Chanfro": 0}
        self.modo_esboco = False
        self.plano_ativo = "XY"  # XY (Superior), XZ (Frontal), YZ (Direito)
        self.ferramenta_esboco = None  # 'retangulo', 'circulo', 'linha'
        self.pontos_clique = []
        self.entidades_esboco = []  # Lista de formas desenhadas no esboço atual
        self.operacao_atual = None

        self._setup_menubar()
        self._setup_ui()
        self._setup_statusbar()
        self._configurar_mouse_3d()
        self.limpar_projeto()

    def _setup_menubar(self):
        menubar = self.menuBar()
        menu_arquivo = menubar.addMenu("Arquivo")
        
        act_novo = QAction("Novo Projeto Limpo", self)
        act_novo.triggered.connect(self.limpar_projeto)
        act_abrir = QAction("Abrir (.STEP / .IGES / .STL)...", self)
        act_abrir.triggered.connect(self.importar_arquivo)
        act_salvar = QAction("Salvar como .STEP (Compatível SolidWorks)...", self)
        act_salvar.triggered.connect(self.exportar_step)
        
        menu_arquivo.addAction(act_novo)
        menu_arquivo.addAction(act_abrir)
        menu_arquivo.addSeparator()
        menu_arquivo.addAction(act_salvar)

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

        # 1. COMMAND MANAGER (Abas estilo SolidWorks)
        self.ribbon = QTabWidget()
        self.ribbon.setMaximumHeight(115)

        # --- ABA RECURSOS ---
        tab_recursos = QWidget()
        lay_rec = QHBoxLayout(tab_recursos)
        lay_rec.setContentsMargins(4, 2, 4, 2)
        lay_rec.addWidget(self._criar_botao_sw("Ressalto/Base\nExtrudado", QStyle.SP_FileDialogNewFolder, lambda: self.abrir_property_manager("extrusao")))
        lay_rec.addWidget(self._criar_botao_sw("Corte\nExtrudado", QStyle.SP_DialogDiscardButton, lambda: self.abrir_property_manager("corte")))
        lay_rec.addWidget(self._criar_botao_sw("Assistente\nde Furação", QStyle.SP_DialogHelpButton, lambda: self.abrir_property_manager("furo_rapido")))
        lay_rec.addWidget(self._separador_vertical())
        lay_rec.addWidget(self._criar_botao_sw("Filete\n(Raio)", QStyle.SP_DialogApplyButton, lambda: self.abrir_property_manager("filete")))
        lay_rec.addWidget(self._criar_botao_sw("Chanfro", QStyle.SP_ArrowDown, lambda: self.abrir_property_manager("chanfro")))
        lay_rec.addWidget(self._separador_vertical())
        lay_rec.addWidget(self._criar_botao_sw("Bloco Rápido\n(Exemplo)", QStyle.SP_ComputerIcon, self.criar_bloco_exemplo))
        lay_rec.addStretch()

        # --- ABA ESBOÇO (FERRAMENTAS DE DESENHO INTERATIVAS) ---
        tab_esboco = QWidget()
        lay_esb = QHBoxLayout(tab_esboco)
        lay_esb.setContentsMargins(4, 2, 4, 2)
        
        self.btn_esboco = self._criar_botao_sw("Abrir/Sair\nEsboço 2D", QStyle.SP_FileIcon, self.alternar_modo_esboco)
        lay_esb.addWidget(self.btn_esboco)
        lay_esb.addWidget(self._criar_botao_sw("Dimensão\nInteligente", QStyle.SP_FileDialogInfoView, self.aplicar_dimensao_inteligente))
        lay_esb.addWidget(self._separador_vertical())
        
        lay_esb.addWidget(self._criar_botao_sw("Linha\n(Polilinha)", QStyle.SP_ArrowForward, lambda: self.selecionar_ferramenta_desenho("linha")))
        lay_esb.addWidget(self._criar_botao_sw("Retângulo\nde Canto", QStyle.SP_DesktopIcon, lambda: self.selecionar_ferramenta_desenho("retangulo")))
        lay_esb.addWidget(self._criar_botao_sw("Círculo", QStyle.SP_DriveDVDIcon, lambda: self.selecionar_ferramenta_desenho("circulo")))
        lay_esb.addWidget(self._separador_vertical())
        lay_esb.addWidget(self._criar_botao_sw("Fechar Perfil\n(Linha)", QStyle.SP_DialogOkButton, self.fechar_polilinha))
        lay_esb.addWidget(self._criar_botao_sw("Limpar\nEsboço", QStyle.SP_TrashIcon, self.limpar_esboco_atual))
        lay_esb.addStretch()

        # --- ABA AVALIAR ---
        tab_aval = QWidget()
        lay_aval = QHBoxLayout(tab_aval)
        lay_aval.addWidget(self._criar_botao_sw("Propriedades\nde Massa", QStyle.SP_DriveHDIcon, self.mostrar_propriedades_massa))
        lay_aval.addWidget(self._criar_botao_sw("Salvar\n.STEP", QStyle.SP_DialogSaveButton, self.exportar_step))
        lay_aval.addStretch()

        self.ribbon.addTab(tab_esboco, "Esboço")
        self.ribbon.addTab(tab_recursos, "Recursos")
        self.ribbon.addTab(tab_aval, "Avaliar")
        main_layout.addWidget(self.ribbon)

        # 2. ÁREA PRINCIPAL
        splitter = QSplitter(Qt.Horizontal)

        # Painel Esquerdo: Árvore de Projeto + PropertyManager
        self.left_stack = QStackedWidget()
        self.left_stack.setMaximumWidth(300)
        self.left_stack.setMinimumWidth(250)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("FeatureManager (Peça1)")
        self.tree.itemClicked.connect(self.ao_clicar_arvore)
        self.left_stack.addWidget(self.tree)

        # PropertyManager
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
        self.lbl_d1 = QLabel("Profundidade / Raio:")
        form.addRow(self.lbl_d1, self.spin_dim1)
        prop_layout.addLayout(form)
        prop_layout.addStretch()

        self.left_stack.addWidget(self.prop_widget)
        splitter.addWidget(self.left_stack)

        # Lado Direito: Barra Heads-Up + Viewport 3D/2D
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        headsup_bar = QHBoxLayout()
        headsup_bar.setContentsMargins(6, 2, 6, 2)
        for nome, func in [
            ("Zoom Ajustar", lambda: self.plotter.reset_camera()),
            ("Normal Ao (Esboço)", self.alinhar_camera_plano),
            ("Vista Isométrica", self.vista_isometrica),
            ("Vista Frontal (XZ)", lambda: self.selecionar_plano("XZ")),
            ("Vista Superior (XY)", lambda: self.selecionar_plano("XY")),
            ("Vista Direita (YZ)", lambda: self.selecionar_plano("YZ")),
        ]:
            b = QPushButton(nome)
            b.setMaximumHeight(24)
            b.clicked.connect(func)
            headsup_bar.addWidget(b)
        headsup_bar.addStretch()
        right_layout.addLayout(headsup_bar)

        self.plotter = QtInteractor(self)
        self.plotter.set_background("#DCE6F2", top="#FFFFFF")
        right_layout.addWidget(self.plotter.interactor)

        splitter.addWidget(right_container)
        splitter.setSizes()
        main_layout.addWidget(splitter)

    def _setup_statusbar(self):
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("Selecione um Plano (Frontal, Superior ou Direito) e clique em 'Abrir Esboço 2D' para desenhar.")

    def _configurar_mouse_3d(self):
        # Captura cliques na área gráfica para desenhar em 2D
        def on_click(obj, event):
            if not self.modo_esboco or not self.ferramenta_esboco:
                return
            click_pos = self.plotter.interactor.GetEventPosition()
            picker = pv.vtk.vtkWorldPointPicker()
            picker.Pick(click_pos, click_pos, 0, self.plotter.renderer)
            pt = picker.GetPickPosition()
            
            # Projeta o ponto 3D no plano 2D ativo e arredonda para grade de 1mm
            if self.plano_ativo == "XY":
