**Language:** [English](README.md) | [Português (BR)](README.pt-BR.md)

# Antigravity Skill: Unity Mobile 3D Map Builder (Blender Python `bpy` → Unity)

Skill open-source para o **Google Antigravity** voltada à criação e edição determinística de **mapas 3D urbanos e naturais leves** no **Blender 4.x (headless)** com exportação pronta para **Unity Mobile (Android de entrada, 45–60 FPS estáveis)**.

## Exemplos — um mapa real construído com esta skill

**Mapa RJ Mobile** — um mapa de cidade no estilo Rio de Janeiro para o jogo **Street Car Rj** (GameSoft BR), construído com esta skill no Blender headless e exportado para Unity Mobile.

- **349.381 triângulos** (teto rígido: 350.000), 24 materiais, 101 assets na Unity, 2.145 BoxColliders
- **Média de 59,7 FPS num Samsung Galaxy A10s** (de entrada, PowerVR GE8320, OpenGL ES 3) em 100 vistas testadas — 0 vistas abaixo de 55 FPS, máximo de 113,3 MB de memória na Unity
- Áreas construídas com a skill: delegacia, complexo de posto de gasolina, obra da prefeitura, igreja Paróquia São José, campo de várzea, praças com chafariz, favela na encosta, Shopping Guanabara

![Avenida principal com posto de gasolina e delegacia, montanhas ao fundo](docs/showcase/rio-avenue.jpg)
*Avenida principal: complexo de posto e delegacia, com as montanhas ao fundo.*

![Favela na encosta com casas coloridas](docs/showcase/favela-hillside.jpg)
*Favela na encosta com casas coloridas e texturas desgastadas.*

![Antes e depois do vidro falso na vitrine do shopping](docs/showcase/shopping-glass-before-after.jpg)
*Antes/depois: vidro falso na vitrine do shopping — opaco, zero Alpha Blending.*

![Rodando a 59,6 FPS num Galaxy A10s](docs/showcase/galaxy-a10s-performance.jpg)
*Rodando liso num Galaxy A10s: média de 59,6 FPS.*

![Fachada do Shopping Guanabara](docs/showcase/shopping-guanabara.jpg)
*Fachada do Shopping Guanabara.*

---

---

## O problema que esta Skill resolve

### 1. Fim da "cegueira espacial" de agentes de IA em cenas 3D
Quem tenta criar ou editar mapas 3D com IA quase sempre esbarra nos mesmos erros:
- Objetos nascendo no meio do asfalto ou bloqueando calçadas e garagens;
- Prédios, postes e bancos flutuando no eixo Z ou enterrados no terreno;
- Postes iluminando a parede da casa e fachadas viradas de costas para a rua;
- O agente editando o quarteirão ou prédio errado porque chutou coordenadas `X/Y`.

Esta Skill impõe um **Protocolo Obrigatório de Precisão Espacial (Regra #0)**: o agente **nunca chuta coordenadas**. Antes de criar ou alterar qualquer malha, ele executa um indexador headless no Blender que gera:
1. `docs/map_registry.json` — inventário completo de objetos, collections, `bbox_min`/`bbox_max`, centróide e papel espacial (`asphalt`, `sidewalk`, `terrain`, `building`, `prop`).
2. `renders/debug_grid_map.png` — planta baixa ortográfica aérea com grade métrica X/Y (a cada 10–20 m) e rótulos legíveis sobre a cena real.

A partir daí, todo posicionamento nasce de um **contrato fechado de polígono e frente** (`docs/<area>_zones.json`), é aterrado via **raycast vertical (Z)** na malha real do piso, alinhado matematicamente à via por **produto escalar (`dot >= 0.92`)** e validado por código antes de renderizar o Gate Visual.

### 2. Performance real em Android de entrada (Unity Mobile)
Além da precisão espacial, a Skill consolida regras de produção validadas em dispositivos móveis de entrada (2–3 GB de RAM, GPU mobile GLES3):
- **Teto rígido de materiais/draw calls** com atlas opacos `2048×2048` (`bleed_px = 4`, `alpha = 255`);
- **Zero Alpha Blending** (vegetação opaca multi-lóbulo, vitrines sem transparência custosa);
- **3 níveis de LOD obrigatórios** (`_LOD0`, `_LOD1` ~45%, `_LOD2` ~15%) + batching espacial por chunks;
- **Trava matemática de UV (`MAX_UV_STRETCH <= 1.40`)** via projeção isométrica e painéis modulares;
- **Oclusão e desgaste gratuitos** via Vertex Color `"Col"` (`BYTE_COLOR` / `CORNER`);
- **Colisores otimizados na Unity** (sem AABB automático bloqueando estacionamentos ou criando pisos fantasma).

---

## Estrutura do repositório

```text
.
├── README.md
├── README.pt-BR.md
├── docs/
│   └── showcase/                                    # Mapa real construído com esta skill (Mapa RJ Mobile)
│       ├── rio-avenue.jpg
│       ├── favela-hillside.jpg
│       ├── shopping-glass-before-after.jpg
│       ├── galaxy-a10s-performance.jpg
│       └── shopping-guanabara.jpg
├── LICENSE
├── .gitignore
└── skills/
    └── unity-mobile-3d-map-builder/
        ├── SKILL.md                                         # Regras principais e fluxo do agente
        ├── SKILL.pt-BR.md
        ├── references/
        │   ├── 01_precisao_espacial_e_coordenadas.md        # Protocolo espacial, Target Lock e eixos Blender ↔ Unity
        │   ├── 02_malha_deterministica_e_blender_armadilhas.md # Malha sem CDT/booleanos e bug CustomData do Blender 4.x
        │   ├── 03_atlas_texturas_html_e_uv_stretch.md       # CC0 + HTML5→PNG, OUTSIDE_DIFF=0 e UV stretch <= 1.40
        │   ├── 04_auditoria_gate_visual_e_unity_mobile.md   # Gate visual, LODGroup, colisores e benchmark ADB
        │   └── 05_quando_usar_ia_3d_mcp.md                  # IA 3D vs Python puro + ferramentas open-source complementares
        └── templates/
            ├── map_spatial_indexer.py                       # Gera map_registry.json + debug_grid_map.png
            ├── grounding_and_collision_guard.py             # Raycast Z, invasão de via, BVH overlap, dot >= 0.92, Target Lock
            ├── mesh_builder_base.py                         # MeshBuilder seguro p/ Blender 4.x (UV + Col + material por nome)
            ├── uv_and_geo_audit.py                          # Auditoria de MAX_UV_STRETCH, tris, materiais e frestas
            ├── contact_sheet_renderer.py                    # Pranchas de contato headless com IDs e proxies 1,80 m / carro
            ├── atlas_html_starter.html                      # Starter de tiles gráficos em HTML5/CSS/SVG → PNG
            └── unity_lod_importer_template.cs               # Importador Unity C# (LODGroup 3 níveis, Static, colisores JSON)
```

---

## Pré-requisitos (100% gratuitos)

- **Blender 4.x LTS** (ex.: 4.2 LTS ou 4.5 LTS) acessível via linha de comando (`blender -b ...`);
- **Python 3.10+** com `Pillow` e `numpy` (`pip install pillow numpy`) para geração de atlas, grade aérea e pranchas de contato;
- **Unity** (2022 LTS ou Unity 6, pipeline Built-In 3D ou URP Mobile);
- **Fontes recomendadas de texturas CC0 gratuitas** (sem risco de licença comercial):
  - [AmbientCG](https://ambientcg.com/) — asfalto, concreto, tijolo, terra, grama, pedras;
  - [Poly Haven](https://polyhaven.com/textures) — pisos, fachadas, madeira, telhados e HDRIs de prévia.

### Ferramentas open-source complementares (opcionais)
Conforme o seu projeto de mapa cresce, vale combinar esta Skill com:
- **[Graphify](https://pypi.org/project/graphifyy/)** (*altamente recomendado* para projetos com 20+ scripts Python/C#): cria um grafo local do código (100% offline, sem custo de tokens) para o agente encontrar funções e classes rapidamente. *Atenção:* chamadas dinâmicas via `sys.path.insert` com alias não entram no grafo — confirme impacto de mudanças com `grep`.
- **[Geometry Script](https://github.com/carson-katri/geometry-script)** (*opcional, requer Blender 5.2+*): API Python tipada para construir árvores de Geometry Nodes e Shaders em código. Não é necessária em pipelines Blender 4.x LTS com `bmesh` determinístico, mas é útil em projetos Blender 5.2+ (lembrando de sempre converter/aplicar modificadores para malha estática antes do FBX).

Mais detalhes em [`references/05_quando_usar_ia_3d_mcp.pt-BR.md`](skills/unity-mobile-3d-map-builder/references/05_quando_usar_ia_3d_mcp.pt-BR.md).

---

## Como instalar no Google Antigravity

O Google Antigravity descobre skills automaticamente tanto no **escopo do projeto** quanto no **escopo global** da sua máquina.

### Opção 1 — Escopo do projeto (recomendado para equipes e Git)
Copie a pasta `skills/unity-mobile-3d-map-builder/` para dentro de `.agents/skills/` na raiz do seu projeto:

```bash
mkdir -p .agents/skills
cp -r caminho/deste-repo/skills/unity-mobile-3d-map-builder .agents/skills/
```

No Windows (PowerShell):
```powershell
New-Item -ItemType Directory -Force -Path ".agents\skills" | Out-Null
Copy-Item -Recurse "caminho\deste-repo\skills\unity-mobile-3d-map-builder" ".agents\skills\"
```

Estrutura esperada no seu projeto:
```text
seu-projeto-mapa/
└── .agents/
    └── skills/
        └── unity-mobile-3d-map-builder/
            ├── SKILL.md
            ├── references/
            └── templates/
```

### Opção 2 — Escopo global (disponível em todos os projetos)
Copie a pasta `skills/unity-mobile-3d-map-builder/` para `~/.gemini/config/skills/`:

- **Linux / macOS:** `~/.gemini/config/skills/unity-mobile-3d-map-builder/`
- **Windows:** `%USERPROFILE%\.gemini\config\skills\unity-mobile-3d-map-builder\`

> O Antigravity aplica carregamento progressivo (*progressive disclosure*): ele lê o cabeçalho da Skill automaticamente e carrega os templates e arquivos de `references/` sob demanda conforme o seu pedido.

---

## Fluxo rápido (5 passos)

```text
1. INDEXAR       → map_spatial_indexer.py gera docs/map_registry.json + renders/debug_grid_map.png
2. CONFIRMAR     → Inspecionar a planta com grade X/Y e gravar docs/<area>_zones.json (Target Lock)
3. CONSTRUIR     → Gerar malha determinística (mesh_builder_base.py) relativa ao polígono + raycast Z
4. AUDITAR       → grounding_and_collision_guard.py + uv_and_geo_audit.py (0 invasões, stretch <= 1.40)
5. GATE VISUAL   → contact_sheet_renderer.py (prancha com IDs + proxies 1,80 m e carro) → exportar Unity
```

---

## 3 prompts prontos para usar no Antigravity

### Prompt 1 — Indexar um mapa já existente antes de editar (sem errar coordenadas)
> Use a skill `unity-mobile-3d-map-builder`. Rode o `map_spatial_indexer.py` no arquivo `blend/city_map.blend` para gerar `docs/map_registry.json` e `renders/debug_grid_map.png`. Abra a imagem da grade aérea, liste todos os quarteirões e prédios existentes com suas coordenadas aproximadas e aguarde eu confirmar qual bloco vamos editar antes de modificar qualquer malha.

### Prompt 2 — Criar um novo quarteirão/lote do zero no local exato
> Use a skill `unity-mobile-3d-map-builder`. Com base em `docs/map_registry.json` e `renders/debug_grid_map.png`, crie o contrato fechado `docs/block_a1_zones.json` para o terreno vazio do quarteirão `Block_A1` (com polígono exato, `front_edge` e `front_dir` apontando para a avenida principal, e lista de objetos intocáveis). Em seguida, construa um pequeno centro comercial modular (LOD0/LOD1/LOD2, atlas opaco 2048², `MAX_UV_STRETCH <= 1.40`, Vertex Color `Col`), rode `grounding_and_collision_guard.py` e `uv_and_geo_audit.py` e gere a prancha de contato com proxy humano de 1,80 m e carro compacto para minha aprovação.

### Prompt 3 — Redistribuir postes e mobiliário urbano sem nenhum virado para a casa ou no asfalto
> Use a skill `unity-mobile-3d-map-builder`. Audite o mapa `blend/city_map.blend` e redistribua postes de iluminação, lixeiras, bancos e árvores ao longo das calçadas da avenida principal. Exija matematicamente via `grounding_and_collision_guard.py`: `PROPS_ON_ASPHALT == 0`, `OVERLAPS_WITH_BUILDINGS == 0`, `GROUNDING_FLOAT <= 0.02 m`, desobstrução de faixas de pedestre/entradas de garagem e orientação com `dot(world_front_or_arm, v_to_road) >= 0.92`. Gere os 3 níveis de LOD em chunks e o JSON de BoxColliders para o importador Unity.

---

## Licença

Distribuído sob licença [MIT](LICENSE). Livre para usar, adaptar e contribuir.
