**Language:** [English](03_atlas_texturas_html_e_uv_stretch.md) | [Português (BR)](03_atlas_texturas_html_e_uv_stretch.pt-BR.md)

# 03 — Atlas de Texturas (CC0 + HTML5→PNG), `OUTSIDE_DIFF = 0` e Controle de UV Stretch

Em jogos mobile na Unity, a maior parte dos gargalos de GPU vem de **materiais demais** (quebrando o batching e multiplicando draw calls) e de **UVs distorcidos** (fazendo fachadas parecerem borradas ou esticadas).

Este guia explica como montar atlas opacos profissionais 100% gratuitos, combinando texturas CC0 + tiles gerados em HTML5/CSS/SVG + ruído procedural, mantendo `MAX_UV_STRETCH <= 1.40`.

---

## 1. Anatomia de um Atlas Mobile Ideal

- **Resolução**: `2048 × 2048` px (ou `1024 × 1024` para blocos pequenos), sempre **Potência de 2 (POT)** para compressão ASTC/ETC2 no Android.
- **Opacidade**: `alpha = 255` em 100% dos pixels (exceto se existir um único atlas explícito de *alpha-clip/cutout* para sinalização horizontal). Zero alpha blending!
- **Sangria (*bleed*)**: **`bleed_px = 4`** ao redor de cada tile (replicando as bordas do tile para fora) + `gap >= 6 px` entre células, evitando linhas coloridas nos mipmaps à distância.
- **Inset de UV**: recue as coordenadas UV em `2 px` para dentro do `rect` (`UV_INSET_PX = 2.0`), garantindo que a filtragem bilinear nunca vaze para o tile vizinho.
- **Manifesto JSON companheiro** (`atlas_<area>.json`):

```json
{
  "atlas_size": [2048, 2048],
  "bleed_px": 4,
  "alpha_opaque": true,
  "rects": {
    "wall_plaster_warm": [6, 6, 500, 500],
    "brick_facade_red": [518, 6, 500, 500],
    "shop_sign_bakery": [6, 518, 500, 244]
  },
  "tile_m": {
    "wall_plaster_warm": [3.0, 3.0],
    "brick_facade_red": [3.0, 3.0],
    "shop_sign_bakery": [4.0, 2.0]
  },
  "subrects": {
    "gate_pedestrian_leaf": [1030, 518, 120, 244]
  },
  "free_regions": [
    [1536, 1536, 512, 512]
  ]
}
```

> **Armadilha clássica:** nunca salve a folha de contato (`*_contact.png`) dentro da pasta `textures/`. Folhas de contato geralmente não são POT e acabam copiadas para a Unity ou reprovadas na auditoria de texturas. Salve-as sempre em `renders/<area>/`.

---

## 2. Pack Base Gratuito: CC0 + HTML5/CSS/SVG → PNG + Procedural

Em vez de depender de geradores pagos ou desenhar tudo manualmente no Photoshop, combine três fontes complementares no mesmo atlas:

### A) Texturas CC0 gratuitas (superfícies naturais e arquitetônicas)
Baixe mapas de cor (*albedo*) gratuitos e livres para uso comercial em:
- **AmbientCG** (`ambientcg.com`) — asfalto, concreto, reboco, tijolo, terra batida, grama, granito;
- **Poly Haven** (`polyhaven.com/textures`) — madeira, telha cerâmica, calçada de pedra, metal oxidado.

Dica técnica: você também pode extrair apenas a **alta frequência** (*high-pass grain*) de uma foto CC0 com `a - GaussianBlur(a)` e misturá-la em superfícies procedurais via NumPy para dar microtextura realista sem marcas óbvias de repetição.

### B) Tiles gráficos em HTML5 / CSS / SVG / Canvas → PNG
Para elementos com **tipografia nítida, molduras, vitrines, portões, janelas, cardápios, placas e adesivos de loja**, HTML5 + CSS + SVG supera qualquer desenho procedural em Pillow:
- Use o template [atlas_html_starter.html](../templates/atlas_html_starter.html);
- Cada tile é um `<div class="tile" data-name="nome_do_slot" style="width:512px;height:256px;">`;
- Renderize cada elemento em PNG de tamanho exato via Playwright/Chromium headless ou `html2canvas` em um servidor local simples;
- **Importante**: use apenas marcas, nomes de lojas e textos 100% fictícios para evitar problemas de marca registrada no jogo.

### C) Superfícies procedurais (NumPy + Pillow)
Ideal para variações rápidas de cor, juntas de azulejo, manchas de umidade na base, sujeira de rodapé, faixas de transição irregular (ex.: terra batida → capim ralo) e empacotamento determinístico (*skyline packer* em grade de `16 px`).

---

## 3. Atualizando Slots Sem Corromper o Resto do Atlas (`OUTSIDE_DIFF = 0`)

Quando um mapa já tem áreas aprovadas usando `atlas_district_2048.png` e você precisa adicionar 2 ou 3 novos tiles nos espaços livres (`free_regions`) ou repintar um slot específico:

1. **Faça backup imutável** do PNG e JSON originais antes de alterar (ex.: `docs/_backup/<area>_pre/`);
2. O script de patch deve ser **idempotente**: sempre lê do backup original, pinta **estritamente** dentro dos retângulos-alvo (`CELLS`) com sua própria sangria de 4 px e grava o novo PNG;
3. **Verificação matemática obrigatória (`OUTSIDE_DIFF == 0`)**:

```python
import numpy as np

# mask = True apenas dentro das células permitidas (incluindo bleed)
diff_outside = np.any(new_rgba[~mask] != orig_rgba[~mask], axis=-1)
outside_diff_px = int(np.count_nonzero(diff_outside))
assert outside_diff_px == 0, f"Atlas corrompido fora das células permitidas: {outside_diff_px} px"
```

4. Se o atlas tiver recortes com transparência (ex.: atlas de sinalização/trim), **preserve o canal alfa** ao recarregar/salvar — achatar para RGB pintaria setas de asfalto com fundo preto.

---

## 4. Como Garantir `MAX_UV_STRETCH <= 1.40` em 100% das Faces

### Fórmula do esticamento (anisotropia)
Para cada face visível, calcule o jacobiano afim entre o plano 3D da face (em metros) e as coordenadas UV (em pixels do atlas) e compare a razão de aspecto ou os valores singulares (`s1 / s2`):

```text
stretch = max((world_w / world_h) / (uv_w / uv_h), (uv_w / uv_h) / (world_w / world_h))
```

Meta obrigatória: **`stretch <= 1.40`** (em construção isométrica com `mesh_builder_base.py`, o normal fica entre `1.00` e `1.15`).

### Duas estratégias corretas conforme o tipo de textura

| Tipo de textura | Como mapear sem esticar | O que NUNCA fazer |
|---|---|---|
| **Superfícies lisas / reboco / pintura / metal** | **Recorte proporcional ("cover")**: mantenha escala uniforme `px/m` e use apenas o sub-retângulo necessário do tile | Esticar o retângulo inteiro `[u0..u1, v0..v1]` numa parede `12 m × 3 m` (gera stretch `4.0`!) |
| **Texturas com padrão repetitivo (tijolo, pedra, telha, cobogó, gradil)** | **Painéis modulares**: subdivida a parede/muro em segmentos de largura `≤ tile_m[0]` (ex.: módulos de `1,8 m` a `3,0 m`), mapeando cada painel com escala isométrica `1:1` | Jogar um tile único de `3 × 3 m` sobre um muro de `18 m` — os tijolos viram listras esticadas |

### UV colapsado ("fachada sumida")
Outro bug frequente é uma face ter largura ou altura UV próxima de zero (`uw ≈ 0` ou `uh ≈ 0`), amostrando apenas 1 pixel de cor sólida do atlas. O auditor [uv_and_geo_audit.py](../templates/uv_and_geo_audit.py) sinaliza automaticamente qualquer face com `uv_collapsed` (`stretch = 999.0`), permitindo corrigir com projeção planar proporcional dentro do próprio tile.

---

## 5. Vitrines e Interiores sem Alpha Blending (Vidro Falso Opaco)

Planos de vidro translúcido (`Alpha Blend`) sobre interiores destroem o FPS em GPUs mobile por causa de *overdraw* e ordenação de transparência.

A técnica comprovada para lojas e edifícios comerciais:
1. **Sem plano de vidro transparente**: deixe o vão fisicamente aberto no `_LOD0` para revelar um interior 3D raso (`3–6 m` de fundo) com gôndolas, balcão e placas em um atlas opaco (com leve auto-iluminação na Unity).
2. **Vidro falso opaco** (`glazing_run`): adicione esquadria de alumínio, montantes finos, puxadores metálicos, adesivos opacos (horário/pagamento) e 2 tiras diagonais muito finas de reflexo claro no plano da vitrine. O cérebro lê "vidro limpo" instantaneamente com **zero custo de transparência**.
3. **LOD1 e LOD2**: substitua o interior 3D por um único quad/decalque opaco de vitrine (`+0.06 m` no LOD1 e `+0.15 m` no LOD2) à frente da fachada fechada, mantendo silhueta e leitura visual com custo mínimo de triângulos.
4. **Colisão da vitrine**: coloque um `BoxCollider` fino no plano exato da vitrine via JSON (`glazing_colliders.json`) — assim o jogador/veículo chega até a porta sem entrar no interior decorativo.
