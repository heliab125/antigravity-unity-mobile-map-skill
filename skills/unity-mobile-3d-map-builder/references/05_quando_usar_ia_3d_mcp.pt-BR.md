**Language:** [English](05_quando_usar_ia_3d_mcp.md) | [Português (BR)](05_quando_usar_ia_3d_mcp.pt-BR.md)

# 05 — Quando Usar IA 3D (MCP) vs Python Puro + Ferramentas Open-Source

Ferramentas generativas de 3D (como Tripo3D, Meshy ou servidores MCP de geração 3D) podem acelerar muito certos assets — mas usadas no lugar errado estragam o orçamento mobile, quebram os LODs e geram trabalho dobrado.

Este guia apresenta uma matriz de decisão prática baseada em testes reais em mapas mobile, além de ferramentas open-source complementares que elevam a produtividade no Google Antigravity.

---

## 1. Matriz de Decisão: IA 3D (MCP) vs Blender Python (`bpy`)

| Tipo de Asset | Melhor abordagem | Por quê |
|---|---|---|
| **Peças escultóricas maciças** (chafariz, estátua, monumento, rocha hero, tronco retorcido) | **IA 3D (MCP) + pós-processamento Python** | Silhueta orgânica complexa difícil de codificar em `bmesh`; forma compacta aguenta bem *Decimate* para LOD1/LOD2 |
| **Arquitetura e edifícios** (casas, prédios, galpões, hospitais, escolas, lojas) | **Blender Python (`bpy`) puro** | Exige medidas exatas em metros, portas/vagas alinhadas ao `scale_spec`, UVs modulares sem stretch (`<= 1.40`) e colisores precisos |
| **Quiosques, bancas, estruturas finas ou vazadas** | **Blender Python (`bpy`) puro** | Modelos gerados por IA frequentemente perdem detalhes funcionais (balcão, placa, freezer) e **rasgam/furam no LOD2** (telhados finos viram furos e pontas quebradas) |
| **Mobiliário urbano e props repetidos** (postes, bancos, lixeiras, abrigos, balizadores) | **Blender Python (`bpy`) puro** | Catálogo único com pivô padronizado, vetor local `local_front_dir` conhecido, LOD0/1/2 coerentes e compartilhamento de 1 atlas |
| **Vegetação mobile** (árvores, palmeiras, arbustos) | **Blender Python (`bpy`) puro** | Copas opacas multi-lóbulo com normais volumétricas, zero alpha blending e controle rigoroso de triângulos (40–250 tris) |
| **Terrenos, ruas, calçadas e encostas** | **Blender Python (`bpy`) puro** | Exige costuras sem frestas, elevação determinística e malha limpa para `MeshCollider` |

---

## 2. Pipeline Obrigatório para Integrar um Asset Gerado por IA (GLB → Unity Mobile)

Nunca jogue um `.glb` gerado por IA direto na Unity. Execute sempre este checklist via script Python no Blender:

1. **Descompactação e importação limpa**: se o `.glb` vier com Meshopt/Draco, descompacte antes se o importador headless reclamar.
2. **Normalização de escala e pivô**:
   - Escale uniformemente para a altura/largura real em metros (ex.: chafariz `4.30 m`);
   - Centralize o pivô em `XY` e alinhe a base exatamente em `Z_min = 0.0` (`GROUNDING_FLOAT == 0.0`);
   - Remova faces escondidas sob a base (`normal.z < -0.9` em `z ≈ 0`).
3. **Geração de 3 LODs**:
   - `_LOD0`: malha limpa (ex.: `1.200–2.000` tris para peça hero);
   - `_LOD1`: `Decimate` ~`45%` (verificando preservação de silhueta e `Z_min`);
   - `_LOD2`: `Decimate` ~`15%` (inspecione no Gate Visual: se surgir furo ou ponta distorcida, simplifique manualmente ou troque por peça Python).
4. **Reempacotamento em atlas opaco compartilhado**:
   - **Cuidado com o teto de materiais!** Cada asset de IA vem com sua própria textura 2K (= +1 material = +draw calls).
   - Faça *bake* do albedo da peça (ou de um conjunto de 2–4 peças da mesma praça) em **um único atlas opaco** (`1024²` ou `2048²`, `bleed_px = 4`, `alpha = 255`, sem mapas PBR desnecessários em shaders `Mobile/Diffuse`) ou encaixe em espaço livre de um atlas existente compatível.
5. **Colisor leve**: crie `BoxCollider`(s) simples no JSON de colisores do módulo em vez de colocar `MeshCollider` na malha esculpida.

---

## 3. Aviso de Licenciamento (Planos Gratuitos de IA 3D)

Antes de publicar um jogo comercial com assets gerados por IA:
- Verifique os termos de uso do plano utilizado: **planos gratuitos** de plataformas de IA 3D frequentemente licenciam os modelos sob **CC-BY 4.0** (exigindo atribuição pública e tornando o modelo público na galeria) ou **proíbem uso comercial**;
- Apenas planos pagos costumam conceder licença comercial privada. Quando houver dúvida ou orçamento zero, prefira malhas Python + texturas **CC0** (AmbientCG / Poly Haven) + tiles HTML5 próprios.

---

## 4. Ferramentas Open-Source Complementares para Projetos Grandes

Se o seu repositório de mapa evoluir de alguns scripts para uma cidade completa com dezenas de módulos Python e C#, duas ferramentas open-source merecem atenção (e uma terceira categoria exige cautela):

### A) `Graphify` (`graphifyy`) — Altamente Recomendado para Projetos Médios/Grandes
- **O que faz**: gera um **grafo local de conhecimento do código** (`scripts/` + `Assets/Editor` + `Assets/Scripts`) 100% offline, sem enviar código para IA externa e sem gastar tokens.
- **Por que ajuda no Antigravity**: quando o projeto passa de ~20 arquivos, em vez de o agente ler 10 scripts inteiros para descobrir onde uma função ou classe vive, ele consulta o grafo (`graphify query` / `graphify explain`) com orçamento reduzido de tokens e vai direto ao ponto.
- **Como manter atualizado**: crie um script curto de atualização local (`GRAPHIFY_BACKEND=none` + `graphify update .`) e configure `.graphifyignore` para ignorar `.blend`, `textures/`, `renders/`, `Library/` e `export/` (indexe apenas código-fonte).
- **Limitação real importante**: chamadas dinâmicas entre pastas via `sys.path.insert` com aliases de módulo podem **não aparecer como arestas no grafo**. Portanto, use o grafo para *localizar* rápido, mas **sempre confirme impacto de refatorações ("quem chama X?") com `grep` / `ripgrep`**.

### B) `Geometry Script` (`carson-katri/geometry-script`) — Opcional (Apenas Blender 5.2+)
- **O que faz**: oferece uma API Python tipada e limpa para escrever árvores de **Geometry Nodes, Shaders e Compositor** como código versionável no Git, gerando nós nativos editáveis no Blender.
- **Quando usar**: excelente se você estiver no **Blender 5.2 ou superior** e quiser sistemas procedurais de dispersão (*scatter*), cercas paramétricas ou terrenos que artistas possam ajustar visualmente depois nos nós.
- **Quando NÃO usar**: se o seu projeto roda em **Blender 4.x LTS** (o add-on exige Blender 5.2+) ou se você prioriza malha 100% determinística via `bmesh` em modo headless. E lembre-se: mesmo usando Geometry Script no Blender 5.2+, **sempre realize e converta o resultado em malha estática limpa** antes de exportar o FBX para a Unity Mobile.

### C) Pacotes Generalistas de Skills para Blender (Blender MCP)
- Existem coleções open-source de dezenas de skills generalistas para Blender (lookdev, iluminação, modelagem artística, escultura, direção de arte via Blender MCP interativo).
- Elas são úteis como **complemento artístico** para peças isoladas ou direção de estilo, mas **não substituem** o protocolo espacial headless, os orçamentos rígidos de draw calls/LODs e as travas de colisão/aterramento desta Skill para mapas mobile na Unity.
