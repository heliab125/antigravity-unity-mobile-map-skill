**Language:** [English](02_malha_deterministica_e_blender_armadilhas.md) | [Português (BR)](02_malha_deterministica_e_blender_armadilhas.pt-BR.md)

# 02 — Malha Determinística e Armadilhas do Blender 4.x

Scripts procedurais que dependem de operadores frágeis do Blender (CDT, booleanos em massa, índices fixos de material ou referências antigas de camadas `CustomData`) funcionam em cenas pequenas e quebram de forma silenciosa ou com crash nativo em mapas reais.

Este guia reúne as lições práticas para construir malhas 100% determinísticas e estáveis no Blender 4.x.

---

## 1. Por que banir `delaunay_2d_cdt` e Booleanos em Terrenos/Ruas

### O problema do CDT (`mathutils.geometry.delaunay_2d_cdt`)
- Pontos quase colineares ao longo de calçadas e meios-fios geram **triângulos finíssimos (slivers)**, furos inesperados, normais invertidas ou falhas totais de triangulação.
- Pequenas variações de ponto flutuante entre execuções mudam a topologia inteira, quebrando costuras entre terreno e rua.

### O problema de modificadores `BOOLEAN` em mapas
- Booleanos em malhas não-manifold (comum em ruas abertas, calçadas ou terrenos) deixam faces duplicadas, *n-gons* degenerados, perda de UVs e *z-fighting* invisível até o build no celular.

### O que usar no lugar (arquitetura determinística)
1. **Terrenos e encostas**:
   - Use **grade regular** (ex.: célula de `4–6 m`) recortada no polígono ou **quadtree adaptativa balanceada 2:1** (`32 / 16 / 8 / 4 m`), fechando nós pendentes em leque pelo centro da folha.
   - Costure a borda da grade ao contorno exato das calçadas por um **zíper parametrizado pelo comprimento de arco**, verificando orientação positiva (área assinada `> 0`) e aplicando `nudge` mínimo em vértices colineares.
   - Valide matematicamente: `sum(area_tris) == area(dominio) - area(buraco)` e `0` triângulos invertidos.
2. **Ruas, ladeiras e calçadas**:
   - Construa **faixas de quads (*quad strips*)** seguindo a polilinha central com perfil transversal explícito e **saia enterrada** (`-0.60 m` nas bordas em encostas) para nunca abrir buraco sob a pista.
3. **Patamares e muros de arrimo**:
   - Modele como prismas fechados cuja base desce até `z_terreno - 1.0 m`.
   - Recorte muros contíguos contra a aresta do vizinho para eliminar sobreposição coplanar (*z-fighting*).
4. **Recortes de integração na montagem (`build_map.py`)**:
   - Quando um novo módulo precisa abrir um vão numa rua/terreno compartilhado (ex.: rebaixar guia de garagem ou encaixar um terreno de lote), use **`bmesh.ops.bisect_plane`** em memória sobre os planos verticais exatos do polígono de corte e remova as faces cujo centróide cai dentro do recorte.
   - Nunca edite o `.blend` compartilhado de ruas no disco: assim cada módulo continua reversível e isolado.

---

## 2. O Bug Crítico de `CustomData` no Blender 4.x (Crash Nativo em `tbbmalloc`)

No Blender 4.x, adicionar uma nova camada de loop em uma malha (`me.uv_layers.new(...)` ou `me.color_attributes.new(...)`) **realoca internamente o buffer `CustomData`** em C++.

### O que causa crash silencioso ou corrupção de heap
```python
# ERRADO — pode causar crash nativo aleatório (tbbmalloc) no Blender 4.x!
uv_layer = me.uv_layers.new(name="UVMap")       # guarda referência ao buffer atual
col_layer = me.color_attributes.new(            # REALOCA o CustomData de loops!
    name="Col", type="BYTE_COLOR", domain="CORNER"
)
uv_layer.data.foreach_set("uv", uv_flat)        # PONTEIRO INVÁLIDO (dangling)!
```

### A forma 100% segura (implementada em `templates/mesh_builder_base.py`)
1. Crie **TODAS** as camadas de loop primeiro, sem guardar referências;
2. Só depois busque cada camada pelo nome e escreva os arrays achatados com `foreach_set`:

```python
# CORRETO — cria todas as camadas antes de acessar .data
me.uv_layers.new(name="UVMap")
me.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")

me.uv_layers["UVMap"].data.foreach_set("uv", uv_flat)
ca = me.color_attributes["Col"]
ca.data.foreach_set("color", col_flat)
me.color_attributes.active_color = ca
me.update()
```

---

## 3. Materiais Sempre pelo Nome (Nunca por Índice Fixo)

Outro erro clássico em pipelines multi-script é gravar `poly.material_index = 2` assumindo a ordem da lista de slots. Assim que um segundo script faz `join` ou acrescenta um material, o índice `2` passa a apontar para outro material e paredes viram asfalto.

### Regras obrigatórias
1. Use sempre uma função `ensure_mat_slot_by_name(obj, mat_name)` que procura o material pelo nome exato em `obj.data.materials` e só dá `append` se ainda não existir.
2. Antes de juntar objetos em chunks (`join`), **padronize a tabela de slots** ou remapeie o `material_index` de cada face pelo nome do material de origem.
3. Deduplique materiais duplicados após `append` (`Mat_Atlas.001` → `Mat_Atlas`) sempre **antes** de recortes e validações finais.

---

## 4. Determinismo e Hashes de Regressão

Quando vários lotes ou quarteirões compartilham o mesmo gerador Python:
- Use sementes derivadas do ID do lote (ex.: `hash_deterministico(lot_id)`), nunca `random.random()` sem seed ou `hash()` nativo do Python (que muda por processo por causa de `PYTHONHASHSEED`).
- Evite empates de ponto flutuante em comparações de borda (`<=` vs `<` sem epsilon explícito).
- Ao alterar um gerador compartilhado, calcule um **hash dos vértices, UVs e `Col`** das áreas já aprovadas para provar que elas saíram **bit-idênticas** antes e depois da mudança.

---

## 5. Geometry Nodes e Modificadores: Sempre Converter em Malha Estática

Se usar Geometry Nodes, Array, Mirror ou Decimate durante a geração:
- **Sempre realize instâncias e aplique modificadores** (`bpy.ops.object.convert(target='MESH')` ou `obj.to_mesh()` com depsgraph avaliado) antes de salvar o módulo final ou exportar FBX;
- Verifique imediatamente após a conversão se as camadas `UVMap` e `Col` foram preservadas e se não surgiram faces de área zero ou vértices soltos;
- Remova faces permanentemente enterradas e voltadas para baixo (`normal.z < -0.9` abaixo do nível do piso) para economizar triângulos sem afetar o visual — mas exija contato real (tolerância `≤ 3–4 mm`) ao remover faces "cobertas" entre volumes adjacentes, pois tolerâncias frouxas (`3 cm`) abrem frestas visíveis na fachada.

---

## 6. Vertex Color `"Col"` para Desgaste e AO Gratuito

No Blender:
- Crie `"Col"` como `type="BYTE_COLOR"`, `domain="CORNER"`.
- Pinte gradientes sutis:
  - Rodapé / base encostada na calçada: `0.68–0.75` (umidade/sujeira);
  - Meio da parede: `0.95–1.00` (nunca escureça a parede inteira, senão o prédio parece cinzento no celular);
  - Sob beirais, marquises e cantos internos: `0.80–0.86` (oclusão ambiental falsa).
- Na prévia do Blender, multiplique `Base Color` por `ShaderNodeVertexColor("Col")` para inspecionar o efeito real no Gate Visual; na Unity, use o shader leve `Mobile/Diffuse × lerp(1, Col, _ColStrength)` (detalhado em `04_auditoria_gate_visual_e_unity_mobile.md`).
