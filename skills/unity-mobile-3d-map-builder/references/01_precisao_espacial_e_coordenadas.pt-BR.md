**Language:** [English](01_precisao_espacial_e_coordenadas.md) | [Português (BR)](01_precisao_espacial_e_coordenadas.pt-BR.md)

# 01 — Precisão Espacial, Ancoragem de Coordenadas e Eixos Blender ↔ Unity

A principal causa de falhas em projetos de mapas 3D conduzidos por IA é a **cegueira espacial**: sem uma âncora numérica e visual verificada, o agente estima coordenadas `X/Y`, ignora desníveis em `Z`, vira props de costas para a pista ou modifica o quarteirão errado.

Este documento detalha o protocolo completo para zerar 100% desses bugs antes da exportação.

---

## 1. Índice Espacial (`docs/map_registry.json`)

Antes de criar ou editar qualquer coisa, execute `templates/map_spatial_indexer.py` em Blender headless. Ele percorre todos os objetos `MESH` da cena, calcula a caixa envolvente em **espaço de mundo** (`matrix_world @ v.co`) e classifica cada objeto por papel espacial:

- `asphalt`: pistas, cruzamentos, faixas de rolamento, rotatórias;
- `sidewalk`: calçadas, meios-fios, canteiros centrais;
- `terrain`: pisos internos de quarteirões, encostas, parques, estacionamentos;
- `building`: prédios, casas, galpões, muros estruturais;
- `prop`: postes, árvores, arbustos, bancos, lixeiras, abrigos, placas.

Exemplo de entrada no `docs/map_registry.json`:

```json
{
  "name": "Block_A1_Commercial_LOD0",
  "collections": ["District_North", "02_Buildings"],
  "role": "building",
  "tris": 1840,
  "bbox_min": [24.0, -68.0, 0.15],
  "bbox_max": [58.0, -32.0, 9.45],
  "centroid": [41.0, -50.0, 4.80],
  "dimensions": [34.0, 36.0, 9.30],
  "materials": ["Mat_District_Atlas"]
}
```

> **Regra prática:** nunca use `obj.location` como centro do objeto. Em mapas montados ou mesclados por chunk, a origem `(0, 0, 0)` pode estar longe da geometria. Use sempre os vértices transformados por `obj.matrix_world`.

---

## 2. Planta Baixa Ortográfica com Grade X/Y (`renders/debug_grid_map.png`)

O mesmo script posiciona uma câmera ortográfica (`ORTHO`) apontada verticalmente para baixo (`-Z`), renderiza o mapa inteiro (ou uma sub-região) e desenha via Pillow:
- **Grade métrica X/Y** a cada `10 m` ou `20 m` com coordenadas legíveis nas bordas;
- **Contornos coloridos por papel** (asfalto, calçada, prédios, terrenos);
- **Rótulos legíveis** com o nome de cada quarteirão/edificação principal no seu centróide.

Por que isso muda tudo: o modelo de visão do agente deixa de "imaginar" o mapa e passa a **enxergar exatamente** onde termina o asfalto, onde começa a calçada e qual quarteirão corresponde a cada nome no `map_registry.json`.

---

## 3. Contrato Fechado de Zona (`docs/<area>_zones.json`) e Target Lock

Depois de cruzar `map_registry.json` + `debug_grid_map.png`, grave um arquivo de contrato antes de escrever código de geometria:

```json
{
  "area_id": "block_a1_commercial",
  "polygon_xy": [
    [24.0, -68.0],
    [58.0, -68.0],
    [58.0, -32.0],
    [24.0, -32.0]
  ],
  "front_edge": [[24.0, -68.0], [58.0, -68.0]],
  "front_dir": [0.0, -1.0],
  "base_z_reference": 0.15,
  "driveway_openings": [
    {"name": "Main_Parking_Entry", "center_xy": [41.0, -68.0], "width_m": 6.0, "depth_m": 4.0}
  ],
  "target_objects": [
    "Block_A1_Terrain",
    "Block_A1_Building_LOD0",
    "Block_A1_Building_LOD1",
    "Block_A1_Building_LOD2",
    "Block_A1_Props_LOD0",
    "Block_A1_Props_LOD1",
    "Block_A1_Props_LOD2"
  ],
  "untouchable_objects": [
    "Road_Asphalt_Main",
    "Sidewalk_City_Main",
    "Block_A2_Residential_LOD0",
    "District_South_*"
  ]
}
```

### Target Lock (trava anti-edição acidental)
- Capture um snapshot (nome + quantidade de vértices/faces + `bbox`) dos objetos fora de `target_objects` antes de rodar o build/montagem.
- Valide no final via `verify_target_lock()` (`OUT_OF_TARGET_SCOPE == 0`).
- Se um recorte pontual for necessário em um objeto compartilhado (ex.: rebaixar meio-fio de entrada de garagem), aplique esse recorte **apenas em memória no script de montagem (`build_map.py`)**, nunca sobrescrevendo o `.blend` compartilhado de ruas no disco.

---

## 4. Aterramento Real (Raycast Vertical no Eixo Z)

Assumir `z = 0.0` ou `z = 0.15` de cabeça falha assim que há rampas, lombadas, encostas ou lotes com degrau.

### Procedimento obrigatório
1. Construa uma `BVHTree` combinada das malhas caminháveis (`sidewalk`, `terrain`, `ground`) em espaço de mundo.
2. Para cada ponto `(x, y)`, dispare um raio de `(x, y, z_top)` na direção `(0, 0, -1)`.
3. Em pisos inclinados, consulte também 4 pontos ao redor da base (`±0.14 m`) e use o menor `z` estável para que nenhum canto da base flutue.
4. Tolerâncias:
   - **Props e mobiliário**: `abs(z_base - z_surface) <= 0.02 m` (`GROUNDING_FLOAT <= 0.02`).
   - **Muros, arrimos e cercas em calçada**: desça uma **saia enterrada de `-0.03 m` a `-0.10 m`** abaixo do nível da calçada para eliminar frestas milimétricas (`WALL_BASE_GAP == 0`).
   - **Ladeiras, escadarias e patamares em encostas**: use saia enterrada de **`-0.60 m` a `-1.00 m`** abaixo da superfície do terreno.
   - **Marcações pintadas no chão** (faixas, vagas, linhas): eleve **`+0.01 m`** acima do piso para evitar *z-fighting* na GPU mobile.

---

## 5. Orientação Matemática de Fachadas e Props (`dot >= 0.92`)

Nunca gire um poste ou fachada "no olho" (`rot_z = 1.57`). Diferentes assets de catálogo podem ter o braço da luminária ou a frente do banco apontando em `+X`, `-Y` ou `+Y` no espaço local.

### Fórmula exata
1. Registre para cada asset do catálogo seu vetor unitário 2D local `local_front_dir` (ou `local_arm_dir` para postes).
2. Calcule o vetor unitário 2D `v_to_road` saindo do ponto do prop perpendicularmente em direção ao eixo da pista mais próxima.
3. Resolva o ângulo `rot_z`:
   ```python
   rot_z = math.atan2(v_to_road[1], v_to_road[0]) - math.atan2(local_front[1], local_front[0])
   ```
4. Na auditoria independente, rotacione `local_front` por `rot_z` e exija:
   ```python
   world_dir = (cos(rz)*lx - sin(rz)*ly, sin(rz)*lx + cos(rz)*ly)
   assert world_dir[0]*vx + world_dir[1]*vy >= 0.92  # desvio máximo ~23°
   ```

Resultado garantido: `POLES_FACING_WRONG_WAY == 0` e `DIRECTIONAL_PROPS_WRONG_WAY == 0`.

---

## 6. Zonas de Exclusão (Asfalto, Faixas, Garagens e Vizinhos)

Antes de aceitar a posição de qualquer prop ou construção, o guarda verifica quatro barreiras:
1. **Asfalto**: raycast na `BVHTree` de `asphalt` deve retornar `None` (`PROPS_ON_ASPHALT == 0`).
2. **Prédios/obstáculos**: `obstacles_bvh.find_nearest_range((x, y, z + 0.45), radius)` não pode colidir com paredes/fachadas (`OVERLAPS_WITH_BUILDINGS == 0`).
3. **Faixas de pedestre e esquinas**: mantenha folga mínima de `2.0 m` das faixas de pedestre e `4.0 m` das esquinas para não obstruir curvas de veículos.
4. **Bocas de garagem / entradas de estacionamento (`driveway_clearance`)**: nenhum poste, lixeira, abrigo ou balizador pode invadir o corredor livre da entrada de veículos (largura da guia rebaixada + `0.5 m` de folga lateral).

---

## 7. Padrões de Escala Urbana (1 BU = 1 m)

Manter medidas reais consistentes evita cidades que parecem "de brinquedo" ou "gigantescas" na câmera do jogador:

| Elemento | Medida padrão recomendada |
|---|---|
| Sistema de unidades | `1 BU = 1 metro`, `+Z` cima, `-Y` frente |
| Faixa de rolamento | `3,30 m` (rua local 2 faixas: `6,60–7,00 m`; avenida 2×2 + canteiro: `14,0 m`) |
| Calçada | `2,50–3,00 m` de largura; meio-fio `0,15 m` de altura |
| Pé-direito residencial | `2,80–3,00 m` por pavimento |
| Porta de pedestre | `0,80 × 2,10 m` |
| Portão de garagem | `2,60 × 2,20 m` |
| Vaga de estacionamento | `2,50 × 5,00 m` |
| Poste urbano | `9,0–11,0 m` de altura; espaçamento `30–35 m` |
| Proxy humano (Gate Visual) | `1,80 m` de altura (`0,77 × 0,41 m` de ombros) |
| Proxy carro compacto / picape | Compacto `4,40 × 1,85 × 1,50 m`; Picape `5,33 × 2,15 × 1,85 m` |

---

## 8. Conversão Exata de Eixos: Blender (Z-up) ↔ Unity (Y-up)

Ao exportar FBX do Blender com a configuração padrão recomendada para Unity:

```python
bpy.ops.export_scene.fbx(
    filepath="export/unity/city_map_chunks.fbx",
    use_selection=True,
    object_types={"MESH"},
    global_scale=1.0,
    apply_unit_scale=True,
    apply_scale_options="FBX_SCALE_ALL",
    axis_forward="-Z",
    axis_up="Y",
    bake_space_transform=True,
    use_mesh_modifiers=True,
    mesh_smooth_type="FACE",
    embed_textures=False,
    path_mode="COPY",
)
```

A tabela de conversão exata entre coordenadas de mundo no Blender e na Unity é:

| Grandeza | Blender (Right-Handed, Z-up) | Unity (Left-Handed, Y-up) |
|---|---|---|
| **Posição / Ponto** | `(bx, by, bz)` | `(-bx, bz, -by)` |
| **Tamanho de BoxCollider** | `(sx, sy, sz)` | `(abs(sx), abs(sz), abs(sy))` |
| **Centro de AABB `[bx0..bx1, by0..by1, bz0..bz1]`** | `(cx, cy, cz)` | `(-0.5*(bx0+bx1), 0.5*(bz0+bz1), -0.5*(by0+by1))` |
| **Vetor horizontal de frente / eixo Y local** | `(fx, fy, 0)` | `(-fx, 0, -fy)` → `Quaternion.LookRotation(fwd, Vector3.up)` |
| **Eixo vertical (altura)** | `+Z` | `+Y` |

### Calibração por Âncora (anti-deriva)
Ao importar `BoxCollider`s a partir de um JSON gerado no Blender, inclua sempre um objeto de referência (`anchor`) com seus `blender_bounds_min` e `blender_bounds_max`. Na Unity, calcule:

```csharp
Vector3 expected = new Vector3(-0.5f * (bmin[0] + bmax[0]), 0.5f * (bmin[2] + bmax[2]), -0.5f * (bmin[1] + bmax[1]));
Vector3 anchorOffset = anchorRenderer.bounds.center - expected;
```

Somar `anchorOffset` a cada colisor garante precisão milimétrica mesmo se o `MapRoot` for transladado na cena da Unity.
