# 🛠️ WS Works 2026 — Software CAD 3D Paramétrico

O **WS Works 2026** é um ambiente de modelagem mecânica e projetos 3D paramétricos desenvolvido em Python, projetado com fluxo de trabalho, árvore de recursos e layout inspirados no **SolidWorks**.

---

## 🚀 Principais Recursos

* **Interface Estilo SolidWorks:**
  * **CommandManager:** Barra superior organizada em abas funcionais (*Esboço*, *Recursos*, *Superfícies*, *Chapa Metálica*, *Montagem* e *Avaliar*).
  * **FeatureManager Design Tree:** Árvore de histórico lateral com planos de referência (*Frontal*, *Superior*, *Direito*), origem e registro sequencial de operações.
  * **PropertyManager:** Painel dinâmico para inserção de medidas precisas em milímetros (`mm`).
  * **Heads-Up View Toolbar:** Controles rápidos de câmera (Vista Isométrica, Frontal, Superior, Direita e Zoom para Ajustar).
* **Esboço 2D Interativo:**
  * Desenho direto nos planos de referência com **Retângulo de Canto**, **Círculo**, **Linha / Polilinha** e **Dimensão Inteligente**.
* **Modelagem Sólida 3D:**
  * **Ressalto/Base Extrudado**, **Corte Extrudado**, **Assistente de Furação**, **Filete (Arredondamento)** e **Chanfro**.
* **Compatibilidade Industrial:**
  * Importação e exportação nativa para **`.STEP` / `.STP`** (100% compatível com SolidWorks, Inventor, Fusion 360 e FreeCAD) e **`.STL`** para impressão 3D.
  * Cálculo automático de **Propriedades de Massa** (Volume em `mm³` e Área de Superfície em `mm²`).

---

## 💻 Tecnologias Utilizadas

* **Python 3**
* **PySide6 (Qt6):** Interface gráfica desktop e painéis paramétricos.
* **CadQuery (OpenCascade):** Núcleo geométrico CAD B-Rep de precisão industrial.
* **PyVista & VTK:** Motor de renderização gráfica 3D interativa.

---

## ⚙️ Como Instalar e Executar

1. **Clone este repositório:**
   ```bash
   git clone https://github.com
   cd ws-works-2026
   ```

2. **Crie e ative um ambiente virtual:**
   ```bash
   python -m venv venv
   .\venv\Scripts\activate
   ```

3. **Instale as dependências:**
   ```bash
   pip install PySide6 cadquery pyvista pyvistaqt
   ```

4. **Execute o software:**
   ```bash
   python ws_works_2026.py
   ```

---

## 🗺️ Próximas Atualizações (Roadmap)
- [ ] Formato de arquivo nativo editável (`.wsprt` e `.wsasm`)
- [ ] Operações avançadas: Revolução, Varredura, Casca (Oco), Espelhar e Padrão Linear
- [ ] Seleção direta de faces e arestas no modelo 3D
- [ ] Ambiente de Montagem com posicionamentos (*Mates*)
