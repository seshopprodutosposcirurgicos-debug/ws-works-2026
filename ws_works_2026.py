#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WS Works 2026 — CAD paramétrico em português, com interface inspirada em CADs profissionais.

Requisitos: cadquery, numpy, pyvista, pyvistaqt e PySide6.
A interface e as operações são uma implementação própria; não substituem o SolidWorks.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

import cadquery as cq
import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox, QPushButton,
    QSpinBox, QSplitter, QStatusBar, QStyle, QTabWidget, QToolBar,
    QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

APP_NAME = "WS Works 2026"
APP_VERSION = "5.0"


@dataclass
class Feature:
    name: str
    operation: str
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass
class SketchProfile:
    kind: str
    width: float = 40.0
    height: float = 30.0
    radius: float = 15.0
    points: list[tuple[float, float]] = field(default_factory=list)


class Viewport(QWidget):
    """Viewport 3D baseado em PyVistaQt."""
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.plotter = QtInteractor(self)
        layout.addWidget(self.plotter)
        self.reset_scene()

    def reset_scene(self) -> None:
        self.plotter.clear()
        self.plotter.set_background("#f4f6f9")
        self.plotter.add_axes()
        self.plotter.show_grid(color="#aab4bf")

    @staticmethod
    def shape_to_mesh(shape: cq.Shape) -> pv.PolyData:
        vertices, triangles = shape.tessellate(0.15, 0.1)
        points = np.asarray(vertices, dtype=np.float64)
        faces = np.asarray([[3, *triangle] for triangle in triangles], dtype=np.int64).ravel()
        return pv.PolyData(points, faces)

    def show_shapes(self, shapes: list[cq.Shape]) -> None:
        self.reset_scene()
        visible = [shape for shape in shapes if shape is not None and not shape.isNull()]
        for shape in visible:
            self.plotter.add_mesh(self.shape_to_mesh(shape), color="#b9c9d8",
                                  show_edges=True, edge_color="#718096",
                                  smooth_shading=True, specular=0.2, specular_power=20)
        if visible:
            self.plotter.reset_camera()
            self.plotter.camera.zoom(1.1)
        else:
            self.plotter.add_text("Crie um esboço e aplique um recurso",
                                  position="upper_left", font_size=11, color="#344054")

    def set_view(self, label: str) -> None:
        views = {"Isométrica": self.plotter.view_isometric,
                 "Frontal": self.plotter.view_yx,
                 "Superior": self.plotter.view_xy,
                 "Direita": self.plotter.view_zy}
        if label in views:
            views[label]()
        self.plotter.reset_camera()


class WSWorks2026(QMainWindow):
    """Aplicativo de modelagem paramétrica com ribbon, árvore e PropertyManager."""
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — [Peça sem título]")
        self.resize(1540, 920)
        self.solid: cq.Shape | None = None
        self.features: list[Feature] = []
        self.snapshots: list[cq.Shape | None] = []
        self.sketch: SketchProfile | None = None
        self.components: list[dict[str, Any]] = []
        self.assembly_mode = False
        self.project_path: Path | None = None
        self.dirty = False
        self.pending_operation: str | None = None
        self._build_ui()
        self._build_menus()
        self._build_statusbar()
        self._apply_theme()
        self.new_part(force=True)

    # Interface
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(3)
        self.ribbon = QTabWidget()
        self.ribbon.setMaximumHeight(120)
        self._add_ribbon_tab("Esboço", [
            ("Novo esboço", QStyle.SP_FileIcon, self.create_sketch),
            ("Retângulo", QStyle.SP_DesktopIcon, lambda: self.create_sketch("rectangle")),
            ("Círculo", QStyle.SP_DriveDVDIcon, lambda: self.create_sketch("circle")),
            ("Polígono", QStyle.SP_ComputerIcon, self.create_polygon),
            ("Dimensão inteligente", QStyle.SP_FileDialogInfoView, self.smart_dimension),
            ("Limpar esboço", QStyle.SP_TrashIcon, self.clear_sketch),
        ])
        self._add_ribbon_tab("Recursos", [
            ("Extrusão", QStyle.SP_FileDialogNewFolder, lambda: self.open_operation("extrusion")),
            ("Revolução", QStyle.SP_BrowserReload, lambda: self.open_operation("revolution")),
            ("Corte", QStyle.SP_DialogDiscardButton, lambda: self.open_operation("cut")),
            ("Furação", QStyle.SP_DialogHelpButton, lambda: self.open_operation("hole")),
            ("Filete", QStyle.SP_DialogApplyButton, lambda: self.open_operation("fillet")),
            ("Chanfro", QStyle.SP_ArrowDown, lambda: self.open_operation("chamfer")),
            ("Casca", QStyle.SP_DriveHDIcon, lambda: self.open_operation("shell")),
            ("Padrão linear", QStyle.SP_FileDialogListView, lambda: self.open_operation("pattern")),
            ("Espelhar YZ", QStyle.SP_FileDialogDetailedView, self.mirror_body),
        ])
        self._add_ribbon_tab("Montagem", [
            ("Nova montagem", QStyle.SP_DirOpenIcon, self.new_assembly),
            ("Inserir STEP", QStyle.SP_FileDialogNewFolder, self.insert_component),
            ("Posicionar", QStyle.SP_DialogYesButton, self.position_component),
        ])
        self._add_ribbon_tab("Avaliar", [
            ("Propriedades de massa", QStyle.SP_DriveHDIcon, self.mass_properties),
            ("Salvar", QStyle.SP_DialogSaveButton, self.save_project),
            ("Exportar STEP/STL", QStyle.SP_DialogApplyButton, self.export_model),
        ])
        root.addWidget(self.ribbon)

        splitter = QSplitter(Qt.Horizontal)
        self.feature_tree = QTreeWidget()
        self.feature_tree.setHeaderLabel("FeatureManager — Árvore de recursos")
        self.feature_tree.setMinimumWidth(225)
        self.feature_tree.setMaximumWidth(315)
        self.feature_tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.feature_tree.itemClicked.connect(self.select_tree_item)
        splitter.addWidget(self.feature_tree)
        self.viewport = Viewport()
        splitter.addWidget(self.viewport)

        panel = QWidget()
        panel.setMinimumWidth(250)
        panel.setMaximumWidth(310)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(8, 8, 8, 8)
        self.property_title = QLabel("PropertyManager")
        self.property_title.setObjectName("PropertyTitle")
        panel_layout.addWidget(self.property_title)
        view_toolbar = QToolBar("Orientação da vista")
        view_toolbar.setMovable(False)
        for label in ("Isométrica", "Frontal", "Superior", "Direita", "Enquadrar"):
            action = QAction(label, self)
            if label == "Enquadrar":
                action.triggered.connect(self.fit_view)
            else:
                action.triggered.connect(lambda checked=False, name=label: self.viewport.set_view(name))
            view_toolbar.addAction(action)
        panel_layout.addWidget(view_toolbar)
        form = QFormLayout()
        self.value_spin = QDoubleSpinBox()
        self.value_spin.setRange(0.01, 100000)
        self.value_spin.setDecimals(3)
        self.value_spin.setValue(20)
        self.value_spin.setSuffix(" mm")
        self.spacing_spin = QDoubleSpinBox()
        self.spacing_spin.setRange(0.01, 100000)
        self.spacing_spin.setDecimals(3)
        self.spacing_spin.setValue(30)
        self.spacing_spin.setSuffix(" mm")
        self.quantity_spin = QSpinBox()
        self.quantity_spin.setRange(1, 100)
        self.quantity_spin.setValue(2)
        form.addRow("Profundidade / valor", self.value_spin)
        form.addRow("Espaçamento", self.spacing_spin)
        form.addRow("Quantidade", self.quantity_spin)
        panel_layout.addLayout(form)
        buttons = QHBoxLayout()
        apply_button = QPushButton("Aplicar recurso")
        apply_button.setObjectName("ApplyButton")
        apply_button.clicked.connect(self.apply_operation)
        cancel_button = QPushButton("Cancelar")
        cancel_button.clicked.connect(self.cancel_operation)
        buttons.addWidget(apply_button)
        buttons.addWidget(cancel_button)
        panel_layout.addLayout(buttons)
        panel_layout.addStretch()
        splitter.addWidget(panel)
        splitter.setSizes([255, 1000, 285])
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

    def _add_ribbon_tab(self, title: str, tools: list[tuple[str, QStyle.StandardPixmap, Callable]]) -> None:
        tab = QWidget()
        row = QHBoxLayout(tab)
        row.setContentsMargins(4, 2, 4, 2)
        row.setSpacing(3)
        for text, icon, callback in tools:
            button = QToolButton()
            button.setText(text)
            button.setIcon(self.style().standardIcon(icon))
            button.setIconSize(QSize(25, 25))
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setMinimumSize(88, 72)
            button.clicked.connect(callback)
            row.addWidget(button)
        row.addStretch()
        self.ribbon.addTab(tab, title)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&Arquivo")
        self._add_action(file_menu, "Nova peça", "Ctrl+N", self.new_part)
        self._add_action(file_menu, "Nova montagem", "Ctrl+Shift+N", self.new_assembly)
        file_menu.addSeparator()
        self._add_action(file_menu, "Abrir projeto…", "Ctrl+O", self.open_project)
        self._add_action(file_menu, "Salvar projeto…", "Ctrl+S", self.save_project)
        file_menu.addSeparator()
        self._add_action(file_menu, "Importar STEP/STP…", "", self.import_step)
        self._add_action(file_menu, "Exportar STEP/STL…", "", self.export_model)
        edit = self.menuBar().addMenu("&Editar")
        self._add_action(edit, "Desfazer recurso", "Ctrl+Z", self.undo)
        self._add_action(edit, "Excluir último recurso", "Delete", self.delete_feature)
        view = self.menuBar().addMenu("&Exibir")
        for label in ("Isométrica", "Frontal", "Superior", "Direita"):
            self._add_action(view, f"Vista {label.lower()}", "", lambda checked=False, n=label: self.viewport.set_view(n))
        self._add_action(view, "Enquadrar modelo", "F", self.fit_view)
        insert = self.menuBar().addMenu("&Inserir")
        self._add_action(insert, "Esboço…", "", self.create_sketch)
        for text, op in (("Extrusão", "extrusion"), ("Revolução", "revolution"), ("Corte", "cut"),
                         ("Furação", "hole"), ("Filete", "fillet"), ("Chanfro", "chamfer"),
                         ("Casca", "shell"), ("Padrão linear", "pattern")):
            self._add_action(insert, text, "", lambda checked=False, operation=op: self.open_operation(operation))
        tools = self.menuBar().addMenu("&Ferramentas")
        self._add_action(tools, "Propriedades de massa", "", self.mass_properties)
        self._add_action(tools, "Dimensão inteligente", "", self.smart_dimension)
        self._add_action(tools, "Espelhar corpo no plano YZ", "", self.mirror_body)
        self.menuBar().addMenu("&Janela")
        help_menu = self.menuBar().addMenu("&Ajuda")
        self._add_action(help_menu, "Sobre o WS Works", "", self.show_about)

    def _add_action(self, menu, text: str, shortcut: str, callback: Callable) -> None:
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(callback)
        menu.addAction(action)

    def _build_statusbar(self) -> None:
        status = QStatusBar()
        self.setStatusBar(status)
        self.status_label = QLabel("Pronto")
        status.addWidget(self.status_label, 1)
        status.addPermanentWidget(QLabel("MMGS | Milímetros"))

    def _apply_theme(self) -> None:
        self.setStyleSheet("""
            QMainWindow, QWidget { background:#eef1f4; color:#263238; font-size:10pt; }
            QTabWidget::pane { border:1px solid #c8d0d8; background:white; }
            QTabBar::tab { background:#e2e7ec; padding:6px 16px; }
            QTabBar::tab:selected { background:white; border-bottom:3px solid #1676bd; }
            QToolButton { border:1px solid transparent; border-radius:3px; padding:3px; }
            QToolButton:hover { border:1px solid #78aadc; background:#e8f3fc; }
            QTreeWidget { background:white; border:1px solid #c8d0d8; }
            QTreeWidget::item { height:24px; }
            QDoubleSpinBox, QSpinBox { background:white; min-height:25px; }
            QPushButton { background:white; border:1px solid #aeb8c2; border-radius:3px; padding:6px; }
            #PropertyTitle { background:#2b579a; color:white; padding:7px; font-weight:bold; }
            #ApplyButton { background:#2e7d32; color:white; font-weight:bold; }
            QStatusBar { background:#dde4ea; }
        """)

    # Projeto e estado
    def confirm_discard_changes(self) -> bool:
        if not self.dirty:
            return True
        answer = QMessageBox.question(self, "Alterações não salvas", "Descartar as alterações atuais?",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return answer == QMessageBox.Yes

    def new_part(self, checked: bool = False, force: bool = False) -> None:
        if not force and not self.confirm_discard_changes():
            return
        self.assembly_mode = False
        self.solid = None
        self.features = []
        self.snapshots = []
        self.components = []
        self.sketch = None
        self.project_path = None
        self.dirty = False
        self.refresh()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — [Peça sem título]")
        self.status_label.setText("Peça nova. Crie um esboço para começar.")

    def new_assembly(self) -> None:
        if not self.confirm_discard_changes():
            return
        self.assembly_mode = True
        self.solid = None
        self.features = []
        self.snapshots = []
        self.components = []
        self.sketch = None
        self.project_path = None
        self.dirty = False
        self.refresh()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — [Montagem sem título]")
        self.status_label.setText("Montagem criada. Insira componentes STEP/STP.")

    def refresh(self) -> None:
        self.feature_tree.clear()
        root = QTreeWidgetItem(["Montagem" if self.assembly_mode else "Peça"])
        if self.assembly_mode:
            for component in self.components:
                root.addChild(QTreeWidgetItem([component["name"]]))
            shapes = [self._translated_component(c) for c in self.components if c.get("shape") is not None]
        else:
            root.addChild(QTreeWidgetItem(["Origem"]))
            root.addChild(QTreeWidgetItem(["Esboço" if self.sketch else "Esboço (vazio)"]))
            for index, feature in enumerate(self.features):
                item = QTreeWidgetItem([feature.name])
                item.setData(0, Qt.UserRole, index)
                root.addChild(item)
            shapes = [self.solid] if self.solid is not None else []
        self.feature_tree.addTopLevelItem(root)
        root.setExpanded(True)
        self.viewport.show_shapes(shapes)

    def mark_dirty(self) -> None:
        self.dirty = True
        if self.project_path:
            self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — [{self.project_path.name}*]")

    # Esboço e dimensionamento básico
    def create_sketch(self, kind: str | None = None) -> None:
        if kind is None:
            selection, ok = QInputDialog.getItem(self, "Novo esboço", "Perfil:", ["Retângulo", "Círculo"], 0, False)
            if not ok:
                return
            kind = "rectangle" if selection == "Retângulo" else "circle"
        if kind == "rectangle":
            width, ok = QInputDialog.getDouble(self, "Esboço retangular", "Largura (mm):", 40, 0.1, 10000, 3)
            if not ok: return
            height, ok = QInputDialog.getDouble(self, "Esboço retangular", "Altura (mm):", 30, 0.1, 10000, 3)
            if not ok: return
            self.sketch = SketchProfile("rectangle", width=width, height=height)
        elif kind == "circle":
            radius, ok = QInputDialog.getDouble(self, "Esboço circular", "Raio (mm):", 15, 0.1, 5000, 3)
            if not ok: return
            self.sketch = SketchProfile("circle", radius=radius)
        self.refresh()
        self.mark_dirty()
        self.status_label.setText("Perfil definido. Use Recursos para criar o sólido.")

    def create_polygon(self) -> None:
        sides, ok = QInputDialog.getInt(self, "Esboço poligonal", "Número de lados:", 6, 3, 32)
        if not ok: return
        radius, ok = QInputDialog.getDouble(self, "Esboço poligonal", "Raio (mm):", 20, 0.1, 5000, 3)
        if not ok: return
        pts = [(radius * math.cos(2 * math.pi * i / sides), radius * math.sin(2 * math.pi * i / sides)) for i in range(sides)]
        self.sketch = SketchProfile("polygon", width=radius, height=radius, points=pts)
        self.refresh()
        self.mark_dirty()
        self.status_label.setText(f"Perfil poligonal de {sides} lados definido.")

    def smart_dimension(self) -> None:
        if self.sketch is None:
            QMessageBox.information(self, "Dimensão inteligente", "Crie ou selecione um esboço primeiro.")
            return
        if self.sketch.kind == "rectangle":
            width, ok = QInputDialog.getDouble(self, "Dimensão inteligente", "Largura (mm):", self.sketch.width, 0.1, 10000, 3)
            if not ok: return
            height, ok = QInputDialog.getDouble(self, "Dimensão inteligente", "Altura (mm):", self.sketch.height, 0.1, 10000, 3)
            if not ok: return
            self.sketch.width, self.sketch.height = width, height
        elif self.sketch.kind == "circle":
            radius, ok = QInputDialog.getDouble(self, "Dimensão inteligente", "Raio (mm):", self.sketch.radius, 0.1, 5000, 3)
            if not ok: return
            self.sketch.radius = radius
        elif self.sketch.kind == "polygon":
            radius, ok = QInputDialog.getDouble(self, "Dimensão inteligente", "Raio (mm):", self.sketch.width, 0.1, 5000, 3)
            if not ok: return
            count = len(self.sketch.points)
            self.sketch.points = [(radius * math.cos(2 * math.pi * i / count), radius * math.sin(2 * math.pi * i / count)) for i in range(count)]
            self.sketch.width = radius
        self.refresh()
        self.mark_dirty()
        self.status_label.setText("Dimensões do esboço atualizadas.")

    def clear_sketch(self) -> None:
        self.sketch = None
        self.refresh()
        self.mark_dirty()
        self.status_label.setText("Esboço removido.")

    def profile_workplane(self) -> cq.Workplane:
        if self.sketch is None:
            raise ValueError("Crie um perfil de esboço primeiro.")
        if self.sketch.kind == "rectangle":
            return cq.Workplane("XY").rect(self.sketch.width, self.sketch.height)
        if self.sketch.kind == "circle":
            return cq.Workplane("XY").circle(self.sketch.radius)
        if self.sketch.kind == "polygon" and len(self.sketch.points) >= 3:
            return cq.Workplane("XY").polyline(self.sketch.points).close()
        raise ValueError("Perfil de esboço inválido.")

    # Recursos CAD
    def open_operation(self, operation: str) -> None:
        titles = {"extrusion": "Ressalto/Base extrudado", "revolution": "Ressalto revolucionado",
                  "cut": "Corte extrudado", "hole": "Assistente de furação", "fillet": "Filete",
                  "chamfer": "Chanfro", "shell": "Casca (oco)", "pattern": "Padrão linear (X)"}
        if operation not in titles: return
        self.pending_operation = operation
        self.property_title.setText(titles[operation])
        defaults = {"extrusion": 20, "revolution": 20, "cut": 20, "hole": 6,
                    "fillet": 2, "chamfer": 1, "shell": 2, "pattern": 30}
        self.value_spin.setValue(defaults[operation])
        self.status_label.setText(f"Configure {titles[operation]} e clique em Aplicar.")

    def apply_operation(self) -> None:
        op = self.pending_operation
        if op is None:
            QMessageBox.information(self, "PropertyManager", "Escolha um recurso na faixa superior primeiro.")
            return
        value = self.value_spin.value()
        previous = self.solid
        try:
            if op == "extrusion":
                if self.sketch is None: raise ValueError("Crie um esboço antes da extrusão.")
                made = self.profile_workplane().extrude(value).val()
                self.solid = made if previous is None else previous.fuse(made).clean()
            elif op == "revolution":
                if self.sketch is None: raise ValueError("Crie um esboço antes da revolução.")
                radius, ok = QInputDialog.getDouble(self, "Revolução", "Raio interno (mm):", 10, 0.1, 5000, 3)
                if not ok: return
                height, ok = QInputDialog.getDouble(self, "Revolução", "Altura do perfil (mm):", value, 0.1, 10000, 3)
                if not ok: return
                width = self.sketch.width if self.sketch.kind == "rectangle" else value
                radial = cq.Workplane("XZ").polyline([(radius, 0), (radius + width, 0), (radius + width, height), (radius, height)]).close().revolve(360, (0, 0), (0, 1)).val()
                self.solid = radial if previous is None else previous.fuse(radial).clean()
            else:
                if previous is None: raise ValueError("Crie um sólido antes deste recurso.")
                if op == "cut":
                    if self.sketch is None: raise ValueError("Crie um perfil antes do corte.")
                    self.solid = previous.cut(self.profile_workplane().extrude(value, both=True).val()).clean()
                elif op == "hole":
                    result = previous
                    count, spacing = self.quantity_spin.value(), self.spacing_spin.value()
                    for i in range(count):
                        x = (i - (count - 1) / 2) * spacing
                        tool = cq.Workplane("XY").center(x, 0).circle(value / 2).extrude(10000, both=True).val()
                        result = result.cut(tool)
                    self.solid = result.clean()
                elif op == "fillet":
                    self.solid = cq.Workplane(obj=previous).edges().fillet(value).val()
                elif op == "chamfer":
                    self.solid = cq.Workplane(obj=previous).edges().chamfer(value).val()
                elif op == "shell":
                    self.solid = cq.Workplane(obj=previous).faces(">Z").shell(-value).val()
                elif op == "pattern":
                    count, spacing = self.quantity_spin.value(), self.spacing_spin.value()
                    self.solid = cq.Compound.makeCompound([previous.translate(cq.Vector(i * spacing, 0, 0)) for i in range(count)])
            if self.solid is None or self.solid.isNull():
                raise ValueError("A geometria resultante é inválida; verifique os parâmetros.")
            self.snapshots.append(previous)
            self.features.append(Feature(self.feature_name(op), op,
                {"value": value, "quantity": self.quantity_spin.value(), "spacing": self.spacing_spin.value()}))
            if op in {"extrusion", "revolution", "cut"}: self.sketch = None
            self.pending_operation = None
            self.property_title.setText("PropertyManager")
            self.refresh()
            self.mark_dirty()
            self.status_label.setText(f"Recurso aplicado: {self.features[-1].name}")
        except Exception as error:
            self.solid = previous
            QMessageBox.critical(self, "Não foi possível aplicar o recurso", str(error))

    @staticmethod
    def feature_name(operation: str) -> str:
        return {"extrusion": "Ressalto/Base extrudado", "revolution": "Ressalto revolucionado",
                "cut": "Corte extrudado", "hole": "Furação", "fillet": "Filete",
                "chamfer": "Chanfro", "shell": "Casca", "pattern": "Padrão linear"}.get(operation, operation)

    def cancel_operation(self) -> None:
        self.pending_operation = None
        self.property_title.setText("PropertyManager")
        self.status_label.setText("Operação cancelada.")

    def undo(self) -> None:
        if not self.features:
            self.status_label.setText("Não há recursos para desfazer.")
            return
        self.features.pop()
        self.solid = self.snapshots.pop() if self.snapshots else None
        self.refresh()
        self.mark_dirty()
        self.status_label.setText("Último recurso desfeito.")

    def delete_feature(self) -> None:
        self.undo()

    def select_tree_item(self, item: QTreeWidgetItem, column: int) -> None:
        index = item.data(0, Qt.UserRole)
        if isinstance(index, int) and 0 <= index < len(self.features):
            feature = self.features[index]
            self.property_title.setText(feature.name)
            self.status_label.setText(f"Recurso: {feature.operation} — {feature.parameters}")

    def mirror_body(self) -> None:
        if self.solid is None:
            QMessageBox.information(self, "Espelhar corpo", "Crie uma peça primeiro.")
            return
        previous = self.solid
        try:
            mirrored = previous.mirror("YZ")
            self.solid = previous.fuse(mirrored).clean()
            self.snapshots.append(previous)
            self.features.append(Feature("Espelhamento do corpo (YZ)", "mirror", {}))
            self.refresh()
            self.mark_dirty()
        except Exception as error:
            self.solid = previous
            QMessageBox.critical(self, "Erro ao espelhar", str(error))

    def fit_view(self) -> None:
        self.viewport.plotter.reset_camera()

    # Montagem
    def insert_component(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Inserir componente STEP", "", "Arquivos STEP/STP (*.step *.stp)")
        if not filename: return
        try:
            shape = cq.importers.importStep(filename).val()
            self.components.append({"name": Path(filename).stem, "path": filename, "shape": shape, "x": 0.0, "y": 0.0, "z": 0.0})
            self.assembly_mode = True
            self.refresh()
            self.mark_dirty()
            self.status_label.setText(f"Componente inserido: {Path(filename).name}")
        except Exception as error:
            QMessageBox.critical(self, "Erro ao importar componente", str(error))

    @staticmethod
    def _translated_component(component: dict[str, Any]) -> cq.Shape:
        return component["shape"].translate(cq.Vector(component.get("x", 0), component.get("y", 0), component.get("z", 0)))

    def position_component(self) -> None:
        if not self.components:
            QMessageBox.information(self, "Montagem", "Insira um componente antes de posicioná-lo.")
            return
        names = [c["name"] for c in self.components]
        name, ok = QInputDialog.getItem(self, "Posicionar componente", "Componente:", names, 0, False)
        if not ok: return
        component = self.components[names.index(name)]
        for axis in ("x", "y", "z"):
            value, ok = QInputDialog.getDouble(self, "Posicionar componente", f"{axis.upper()} (mm):", component[axis], -100000, 100000, 3)
            if not ok: return
            component[axis] = value
        self.refresh()
        self.mark_dirty()

    # Arquivos e intercâmbio
    @staticmethod
    def shape_to_step_text(shape: cq.Shape) -> str:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shape.step"
            cq.exporters.export(shape, str(path), exportType="STEP")
            return path.read_text(encoding="utf-8", errors="replace")

    @staticmethod
    def shape_from_step_text(text: str) -> cq.Shape:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shape.step"
            path.write_text(text, encoding="utf-8")
            return cq.importers.importStep(str(path)).val()

    def save_project(self) -> None:
        if self.project_path is None:
            default = "Montagem.wsasm" if self.assembly_mode else "Peca.wsprt"
            filename, _ = QFileDialog.getSaveFileName(self, "Salvar projeto", default, "Projetos WS (*.wsprt *.wsasm);;JSON (*.json)")
            if not filename: return
            self.project_path = Path(filename)
        try:
            payload = {"application": APP_NAME, "version": 1,
                       "type": "assembly" if self.assembly_mode else "part",
                       "features": [asdict(f) for f in self.features],
                       "solid_step": self.shape_to_step_text(self.solid) if self.solid is not None else None,
                       "components": []}
            for component in self.components:
                saved = {k: v for k, v in component.items() if k != "shape"}
                saved["step"] = self.shape_to_step_text(component["shape"])
                payload["components"].append(saved)
            self.project_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self.dirty = False
            self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — [{self.project_path.name}]")
            self.status_label.setText(f"Projeto salvo: {self.project_path}")
        except Exception as error:
            QMessageBox.critical(self, "Erro ao salvar projeto", str(error))

    def open_project(self) -> None:
        if not self.confirm_discard_changes(): return
        filename, _ = QFileDialog.getOpenFileName(self, "Abrir projeto WS", "", "Projetos WS (*.wsprt *.wsasm);;Todos os arquivos (*.*)")
        if not filename: return
        try:
            payload = json.loads(Path(filename).read_text(encoding="utf-8"))
            self.assembly_mode = payload.get("type") == "assembly"
            step_text = payload.get("solid_step")
            self.solid = self.shape_from_step_text(step_text) if step_text else None
            self.features = [Feature(**item) for item in payload.get("features", [])]
            self.snapshots = []
            self.components = []
            for saved in payload.get("components", []):
                component = dict(saved)
                text = component.pop("step", None)
                if text:
                    component["shape"] = self.shape_from_step_text(text)
                    self.components.append(component)
            self.project_path = Path(filename)
            self.sketch = None
            self.dirty = False
            self.refresh()
            self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — [{self.project_path.name}]")
            self.status_label.setText(f"Projeto aberto: {filename}")
        except Exception as error:
            QMessageBox.critical(self, "Erro ao abrir projeto", f"O arquivo não pôde ser aberto.\n\n{error}")

    def import_step(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Importar STEP", "", "Arquivos STEP/STP (*.step *.stp)")
        if not filename: return
        try:
            self.solid = cq.importers.importStep(filename).val()
            self.features = [Feature(Path(filename).name, "import", {"source": filename})]
            self.snapshots = [None]
            self.assembly_mode = False
            self.project_path = None
            self.refresh()
            self.mark_dirty()
            self.status_label.setText(f"Arquivo importado: {Path(filename).name}")
        except Exception as error:
            QMessageBox.critical(self, "Erro ao importar STEP", str(error))

    def export_model(self) -> None:
        if self.assembly_mode:
            shapes = [self._translated_component(c) for c in self.components if c.get("shape") is not None]
            shape = cq.Compound.makeCompound(shapes) if shapes else None
        else:
            shape = self.solid
        if shape is None:
            QMessageBox.warning(self, "Exportar", "Não há geometria para exportar.")
            return
        filename, selected = QFileDialog.getSaveFileName(self, "Exportar modelo", "modelo.step", "STEP (*.step *.stp);;STL (*.stl)")
        if not filename: return
        try:
            is_stl = selected.startswith("STL") or filename.lower().endswith(".stl")
            if is_stl and not filename.lower().endswith(".stl"): filename += ".stl"
            if not is_stl and not filename.lower().endswith((".step", ".stp")): filename += ".step"
            cq.exporters.export(shape, filename, exportType="STL" if is_stl else "STEP")
            self.status_label.setText(f"Exportado: {filename}")
            QMessageBox.information(self, "Exportação concluída", f"Arquivo salvo em:\n{filename}")
        except Exception as error:
            QMessageBox.critical(self, "Erro ao exportar", str(error))

    def mass_properties(self) -> None:
        shape = self.solid
        if shape is None and self.assembly_mode and self.components:
            shape = cq.Compound.makeCompound([self._translated_component(c) for c in self.components])
        if shape is None:
            QMessageBox.information(self, "Propriedades de massa", "Ainda não há geometria.")
            return
        try:
            bounds, center = shape.BoundingBox(), shape.Center()
            QMessageBox.information(self, "Propriedades geométricas",
                f"Volume: {shape.Volume():.3f} mm³\nÁrea: {shape.Area():.3f} mm²\n"
                f"Dimensões: {bounds.xlen:.3f} × {bounds.ylen:.3f} × {bounds.zlen:.3f} mm\n"
                f"Centroide: ({center.x:.3f}, {center.y:.3f}, {center.z:.3f}) mm")
        except Exception as error:
            QMessageBox.critical(self, "Propriedades geométricas", str(error))

    def show_about(self) -> None:
        QMessageBox.about(self, f"Sobre {APP_NAME}", f"{APP_NAME} {APP_VERSION}\nAplicativo CAD paramétrico em desenvolvimento.\nA interface é inspirada em CADs profissionais e não é uma cópia do SolidWorks.")

    def closeEvent(self, event) -> None:
        event.accept() if self.confirm_discard_changes() else event.ignore()


def global_exception_handler(exc_type, exc_value, exc_tb) -> None:
    details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    print(details, file=sys.stderr)
    try:
        QMessageBox.critical(None, "Erro inesperado", str(exc_value))
    except Exception:
        pass


def main() -> int:
    sys.excepthook = global_exception_handler
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = WSWorks2026()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
