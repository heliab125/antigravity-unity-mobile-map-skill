**Language:** [English](SKILL.md) | [Português (BR)](SKILL.pt-BR.md)

---
name: unity-mobile-3d-map-builder
description: >-
  Use esta skill sempre que o usuário pedir para criar, editar, expandir,
  otimizar ou auditar mapas 3D urbanos ou naturais no Blender Python (bpy)
  com destino à Unity Mobile (Android de entrada). Impõe precisão espacial
  obrigatória (indexação de cena, grade aérea X/Y, contrato de polígono/frente,
  raycast vertical Z, orientação por produto escalar dot >= 0.92, Target Lock e
  guarda de colisão) além de arquitetura mobile determinística (atlas opacos
  2048x2048, 3 LODs, MAX_UV_STRETCH <= 1.40, Vertex Color Col e Gate Visual).
  Exige que o usuário forneça texturas prontas antes de construir — nunca
  inventar texturas genéricas.
---

# Unity Mobile 3D Map Builder (Blender Python `bpy` → Unity)

Esta skill elimina a **cegueira espacial** em pipelines 3D com IA e garante mapas determinísticos, auditáveis e capazes de rodar a **45–60 FPS em dispositivos Android de entrada**.

## Entrada obrigatória — Traga suas próprias texturas

> **PARE se não houver texturas.** Nunca comece a construir com texturas genéricas.

O Antigravity não pode fotografar sua rua, suas fachadas ou seus telhados. Se você não fornecer texturas prontas, ele vai preencher o atlas com placeholders genéricos — cores chapadas, ruído procedural, fachadas que não parecem com nada — e o mapa vai parecer falso. Corrigir isso depois significa reconstruir o atlas e refazer os UVs, então acerte as texturas **antes** da Etapa 1.

**Antes de começar, o usuário precisa fornecer:**
- Fotos/texturas de fachada dos prédios (lojas, casas, igreja, delegacia etc.);
- Texturas de piso: asfalto, calçada, terra, grama, paralelepípedo;
- Texturas de telhado, parede, porta, janela e letreiros;
- Fotos de referência do lugar real em que o mapa se baseia.

Formato preferido: PNG ou JPG, quadrado em potência de dois (`1024×1024` ou `2048×2048`), sem costura (tileable) quando possível, sRGB. Um pack CC0 (ex.: AmbientCG, Poly Haven) vale como "texturas prontas" — mas só se o usuário tiver escolhido os tiles específicos.

**Regra rígida:** se uma superfície não tiver textura fornecida, **peça ao usuário e aguarde** — não substitua por cor genérica, padrão procedural ou placeholder. O Gate Visual deve ser reprovado se qualquer superfície visível usar textura genérica.

---

## Regra #0 — Nunca Chute Coordenadas

> **PROIBIDO** inventar coordenadas `(x, y, z)`, editar um objeto por suposição de nome ou posicionar props sem raycast real na malha do mapa.

Todo trabalho de criação ou edição segue obrigatoriamente o fluxo fechado de 5 etapas:

```text
1. INDEXAR  →  2. CONFIRMAR ALVO  →  3. CONSTRUIR  →  4. AUDITAR  →  5. GATE VISUAL
```

### Etapa 1 — Indexar a cena antes de tocar em qualquer malha
Execute [map_spatial_indexer.py](./templates/map_spatial_indexer.py) em Blender headless sobre o `.blend` atual:

```bash
blender -b blend/city_map.blend --python templates/map_spatial_indexer.py -- --out-dir docs/ --render-out renders/debug_grid_map.png --grid-step 20
```

Saídas obrigatórias:
- `docs/map_registry.json`: inventário completo de objetos `MESH`, collections, `bbox_min`, `bbox_max`, centróide, contagem de triângulos e papel espacial (`asphalt`, `sidewalk`, `terrain`, `building`, `prop`).
- `renders/debug_grid_map.png`: planta baixa ortográfica aérea com grade métrica `X/Y` a cada 10–20 m e rótulos legíveis dos quarteirões/objetos.

### Etapa 2 — Confirmar Alvo e travar escopo (Contrato de Zona + Target Lock)
1. **Inspecione visualmente** `renders/debug_grid_map.png` em conjunto com `docs/map_registry.json`.
2. Grave um contrato fechado em `docs/<area>_zones.json` contendo:
   - `polygon_xy`: polígono exato (CCW) do lote/terreno em metros;
   - `front_edge`: par de vértices da testada voltada para a rua principal;
   - `front_dir`: vetor unitário 2D apontando do lote para a pista;
   - `target_objects`: lista explícita de objetos que este ciclo tem permissão para criar/modificar (**Target Lock**);
   - `untouchable_objects`: lista explícita de áreas finalizadas/intocáveis.
3. Em caso de ambiguidade sobre qual quarteirão ou prédio editar, **pergunte ao usuário mostrando os IDs da grade aérea antes de gerar código**.

### Etapa 3 — Construir de forma modular e relativa ao contrato
- **Coordenadas relativas**: derive todas as posições de prédios, muros, entradas e props a partir de `polygon_xy`, `front_edge` e `front_dir` — nunca números soltos "de cabeça".
- **Aterramento real (eixo Z)**: consulte a altura da malha real do piso/terreno via `raycast_ground_z()` de [grounding_and_collision_guard.py](./templates/grounding_and_collision_guard.py).
  - Objetos soltos (props, postes, bancos): `GROUNDING_FLOAT <= 0.02 m`.
  - Muros, arrimos, patamares e fundações em encostas: **saia enterrada de `-0.03 m` a `-0.60 m`** (ou `-1.0 m` em patamares de morro) abaixo do terreno para zero fresta.
- **Orientação matemática de fachadas e props**: use `align_rotation_to_road()` verificando `dot(world_front_or_arm, v_to_road) >= 0.92`. Isso garante zero poste iluminando casa e zero fachada de costas para a rua.
- **Somente as texturas fornecidas**: construa cada superfície a partir das texturas fornecidas pelo usuário (ver Entrada obrigatória acima). Nunca invente uma textura genérica para uma superfície sem textura — peça ao usuário.
- **Malha determinística e segura para Blender 4.x**: use [mesh_builder_base.py](./templates/mesh_builder_base.py) (UV isométrica, Vertex Color `"Col"`, criação de todas as camadas de loop antes de `foreach_set` e atribuição de materiais sempre pelo **nome**).
- **Modularidade por arquivo**: crie 1 `.blend` por área/bloco (`blend/<area>_module.blend`) + script de montagem central (`build_map.py`) que anexa módulos e recorta geometria antiga em memória sem corromper `.blend` compartilhados.

### Etapa 4 — Auditar matematicamente antes de renderizar
Execute os guardas de código (bloqueadores — qualquer falha impede avançar):
1. [grounding_and_collision_guard.py](./templates/grounding_and_collision_guard.py):
   - `PROPS_ON_ASPHALT == 0`
   - `OVERLAPS_WITH_BUILDINGS == 0`
   - `OUT_OF_TARGET_SCOPE == 0` (nenhum objeto fora do Target Lock foi tocado)
   - `WRONG_WAY_ORIENTATIONS == 0` (`dot >= 0.92`)
   - `GROUNDING_FLOAT <= 0.02 m`
   - Desobstrução de faixas de pedestres e entradas de garagem (`driveway_clearance`).
2. [uv_and_geo_audit.py](./templates/uv_and_geo_audit.py):
   - `MAX_UV_STRETCH <= 1.40` em todas as faces visíveis;
   - Orçamento de triângulos por LOD e da cena inteira dentro do teto;
   - Materiais dentro do teto global e zero Alpha Blending;
   - Zero faces degeneradas (área ≈ 0), zero vértices soltos e verificação de frestas de base.

### Etapa 5 — Gate Visual obrigatório antes de exportar para a Unity
Gere pranchas de contato baratas em tokens usando [contact_sheet_renderer.py](./templates/contact_sheet_renderer.py):
- Múltiplos ângulos (frente da rua, 3/4 baixo, aérea) reunidos em 1 imagem etiquetada com o ID do bloco/lote e status da auditoria;
- Inclua **proxies de escala** na prévia (humano `1,80 m` e veículo compacto `4,40 × 1,85 × 1,50 m`) para validar pé-direito, portas, calçadas e vagas no olho;
- Só exporte FBX e importe na Unity após o usuário aprovar o Gate Visual.

---

## Regras de Arquitetura Mobile (Unity Android)

| Regra | Alvo / Limite | Por quê |
|---|---|---|
| **Escala e eixos** | `1 BU = 1 m`, `+Z` cima, `-Y` frente | Alinhamento exato com `scale_spec` e exportação FBX para Unity (`(-bx, bz, -by)`) |
| **Teto de materiais** | ≤ 20–25 materiais no mapa todo | Cada material extra multiplica draw calls em mobile |
| **Atlas de texturas** | PNG `2048×2048` (POT), `bleed_px = 4`, `alpha = 255` | Mipmap limpo sem sangramento; zero folha de contato dentro de `textures/` |
| **Zero Alpha Blending** | `0` materiais translúcidos/transparentes | Overdraw de alpha blending derruba GPUs mobile em tiles; use copas opacas multi-lóbulo e vitrines opacas |
| **3 níveis de LOD** | `_LOD0` (100%), `_LOD1` (~45%), `_LOD2` (~15%) | Terrenos (`*_Terrain`) não têm LOD; interiores 3D rasos só no `_LOD0` (decalques em LOD1/2) |
| **UV Stretch** | `MAX_UV_STRETCH <= 1.40` | Recorte proporcional (*cover*) em paredes lisas; painéis modulares em tijolo/pedra/telha |
| **Vertex Color `"Col"`** | `BYTE_COLOR`, domínio `CORNER` | AO falso, umidade no rodapé e sombra sob beiral a custo quase zero de GPU |
| **Malha estática limpa** | Aplicar Geometry Nodes/modificadores | Evita divergência no FBX e explosão de vértices na Unity |
| **Colisores Unity** | `MeshCollider` no chão/terrenos + `BoxCollider` via JSON | **Nunca** usar `BoxCollider` AABB automático em terrenos ou prédios com recuo/marquise |

---

## Orquestração com Subagentes no Antigravity

Em mapas grandes, evite poluir a janela de contexto de um único agente. Divida o trabalho entre papéis focados usando subagentes:

1. **Subagente de Auditoria Espacial**: executa `map_spatial_indexer.py`, lê `map_registry.json` + `debug_grid_map.png` e propõe o contrato `docs/<area>_zones.json`.
2. **Subagente Construtor**: gera atlas/tiles e constrói a geometria modular (`mesh_builder_base.py`) estritamente dentro do polígono e do Target Lock.
3. **Subagente de Gate Visual e Auditoria Independente**: roda `grounding_and_collision_guard.py`, `uv_and_geo_audit.py` e `contact_sheet_renderer.py` em modo somente leitura, comparando com o contrato.
4. **Subagente de Integração Unity**: atualiza o script de montagem `build_map.py`, exporta FBX + texturas + JSON de colisores e sincroniza o importador C# ([unity_lod_importer_template.cs](./templates/unity_lod_importer_template.cs)).

---

## Referências Técnicas (leitura sob demanda)

Carregue apenas o guia necessário para a etapa atual:

1. [01_precisao_espacial_e_coordenadas.pt-BR.md](./references/01_precisao_espacial_e_coordenadas.pt-BR.md) — Indexação espacial, grade ortográfica, contrato de polígono/frente, raycast Z, Target Lock e conversão de eixos Blender ↔ Unity.
2. [02_malha_deterministica_e_blender_armadilhas.pt-BR.md](./references/02_malha_deterministica_e_blender_armadilhas.pt-BR.md) — Por que banir `delaunay_2d_cdt` e booleanos frágeis, o bug real de realocação de `CustomData` no Blender 4.x e gestão segura de slots de material.
3. [03_atlas_texturas_html_e_uv_stretch.pt-BR.md](./references/03_atlas_texturas_html_e_uv_stretch.pt-BR.md) — Pack base CC0 + tiles HTML5/CSS/SVG → PNG, atualização de slots com `OUTSIDE_DIFF = 0` e controle de `MAX_UV_STRETCH`. As texturas devem vir do usuário — nunca placeholders genéricos.
4. [04_auditoria_gate_visual_e_unity_mobile.pt-BR.md](./references/04_auditoria_gate_visual_e_unity_mobile.pt-BR.md) — Métricas numéricas, pranchas de contato com proxies, configuração Unity (`LODGroup`, `Static`, colisores, shader Vertex Color) e benchmark genérico via ADB.
5. [05_quando_usar_ia_3d_mcp.pt-BR.md](./references/05_quando_usar_ia_3d_mcp.pt-BR.md) — Quando combinar IA 3D (MCP) vs Python puro, licenciamento de planos gratuitos e ferramentas open-source complementares (`Graphify`, `Geometry Script`).

## Templates Prontos

- [map_spatial_indexer.py](./templates/map_spatial_indexer.py)
- [grounding_and_collision_guard.py](./templates/grounding_and_collision_guard.py)
- [mesh_builder_base.py](./templates/mesh_builder_base.py)
- [uv_and_geo_audit.py](./templates/uv_and_geo_audit.py)
- [contact_sheet_renderer.py](./templates/contact_sheet_renderer.py)
- [atlas_html_starter.html](./templates/atlas_html_starter.html)
- [unity_lod_importer_template.cs](./templates/unity_lod_importer_template.cs)
