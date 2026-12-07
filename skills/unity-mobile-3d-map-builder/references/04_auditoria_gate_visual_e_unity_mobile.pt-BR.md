**Language:** [English](04_auditoria_gate_visual_e_unity_mobile.md) | [Português (BR)](04_auditoria_gate_visual_e_unity_mobile.pt-BR.md)

# 04 — Auditoria, Gate Visual, Integração Unity Mobile e Benchmark ADB

Nenhum módulo 3D deve ir para a Unity sem passar por dois filtros consecutivos: **Auditoria Numérica (código)** e **Gate Visual (olho humano + proxies de escala)**. Depois de integrado, a validação final é medida na Unity e no aparelho Android real.

---

## 1. Checklist de Métricas Numéricas (Bloqueadores)

Execute [grounding_and_collision_guard.py](../templates/grounding_and_collision_guard.py) e [uv_and_geo_audit.py](../templates/uv_and_geo_audit.py) em modo headless após cada build:

| Métrica | Limite obrigatório |
|---|---|
| `PROPS_ON_ASPHALT` | `0` |
| `OVERLAPS_WITH_BUILDINGS` | `0` |
| `OUT_OF_TARGET_SCOPE` (Target Lock) | `0` |
| `WRONG_WAY_ORIENTATIONS` (`dot < 0.92`) | `0` |
| `GROUNDING_FLOAT` | `<= 0.02 m` (muros/arrimos com saia enterrada `-0.03` a `-0.60 m`) |
| `DRIVEWAY_INTRUSIONS` | `0` |
| `MAX_UV_STRETCH` | `<= 1.40` (faces visíveis `>= 0.02 m²`) |
| `COLLAPSED_UV_FACES` | `0` |
| `ALPHA_BLENDING_MATERIALS` | `0` |
| `NON_POT_TEXTURES` | `0` |
| `ZERO_AREA_FACES` / `LOOSE_VERTS` | `0` / `0` |
| **Proporção LOD1 / LOD2** | LOD1 `~45–50%` do LOD0; LOD2 `~15%` do LOD0 |
| **Teto de triângulos (cena completa LOD0)** | Definido pelo projeto (ex.: `<= 350.000` tris para cidade inteira; `<= 100.000` tris por vista ao nível do chão) |
| **Teto de materiais ativos** | Definido pelo projeto (ex.: `<= 25` materiais no mapa inteiro) |

---

## 2. Gate Visual Barato em Tokens (Pranchas de Contato + Proxies)

Enviar dezenas de capturas soltas consome tokens e dificulta a revisão. Em vez disso, use [contact_sheet_renderer.py](../templates/contact_sheet_renderer.py) para gerar **1 prancha de contato por bloco/área**:

- **3 vistas padrão por alvo**:
  1. `FRENTE (rua)`: nível do pedestre (`z ≈ 1.7 m`), conferindo fachada, portas, calçada e letreiros;
  2. `3/4 BAIXO`: conferindo volumetria, quinas, beirais, telhados e encaixe no vizinho;
  3. `AÉREA / CONTEXTO`: conferindo limites do lote, recuos, estacionamento e integração com a rua.
- **Proxies de escala obrigatórios na prévia** (ocultados antes do FBX final):
  - **Humano**: bloco/silhueta `0.77 × 0.41 × 1.80 m` posicionado na calçada/entrada;
  - **Veículo compacto**: `1.85 × 4.40 × 1.50 m` posicionado na pista ou vaga de estacionamento.
- **Faixa de cabeçalho na prancha**: exibe ID do lote/bloco, contagem de triângulos LOD0/1/2, `max_uv_stretch` e lista de alertas (verde se zerado, vermelho se houver anomalia).
- **Lembrete de Vertex Color na prévia**: garanta que o material de prévia no Blender multiplique `"Col"` (com o mesmo peso configurado na Unity), senão o Gate Visual não reflete o sombreamento que aparecerá no aparelho.

---

## 3. Configuração Otimizada na Unity Mobile

Use o template [unity_lod_importer_template.cs](../templates/unity_lod_importer_template.cs) como ponto de partida. Regras críticas descobertas em produção:

### A) `LODGroup` de 3 níveis + Ajuste de Limiar em Chunks de Props
- Objetos nomeados `BaseName_LOD0`, `BaseName_LOD1`, `BaseName_LOD2` são agrupados automaticamente em um `GameObject` pai `BaseName` com `LODGroup`.
- Transições base recomendadas:
  - `LOD0`: `0.18` (prédios) / `0.16` (props);
  - `LOD1`: `0.06` / `0.055`;
  - `LOD2`: `0.015` / `0.012` (culling abaixo disso).
- **Atenção para chunks grandes de props (~80–100 m):** o `LODGroup` mede o tamanho relativo na tela usando o *bounding box* do chunk inteiro! Com limiar `0.16`, um chunk de 90 m fica preso em `LOD0` até ~540 m de distância, desperdiçando dezenas de milhares de triângulos. **Multiplique os limiares dos chunks de props por `PropsLodScale = 3f..4f`** (limitado a `<= 0.95f`) para que `LOD0` troque para `LOD1` por volta de ~130 m.

### B) Static Flags e Batching
Marque todas as geometrias estáticas do mapa com:
```csharp
StaticEditorFlags.BatchingStatic | StaticEditorFlags.OccludeeStatic | StaticEditorFlags.OccluderStatic
```
Isso habilita *Static Batching* (reduzindo draw calls entre objetos com o mesmo atlas) e prepara a cena caso decida assar *Occlusion Culling*.

### C) Colisores Leves — O Erro Fatal do `BoxCollider` AABB Automático
> **NUNCA** adicione `AddComponent<BoxCollider>()` automático sobre terrenos ou prédios com recuo, marquise ou estacionamento!

Um `BoxCollider` AABB envolve a altura máxima inteira do objeto:
- Em terrenos inclinados ou com degraus, cria **pisos fantasma** (veículos flutuando 20–30 cm acima do chão);
- Em prédios em L ou com estacionamento frontal, cria **paredes invisíveis** fechando o acesso até a porta.

**Solução correta:**
1. **`MeshCollider` estático** nos chunks de chão (`Ground_*`), terrenos de lote (`*_Terrain`) e fachadas estruturais complexas, sempre ativando `PlayerSettings.bakeCollisionMeshes = true` no build (permite que malhas não-*Read/Write* do FBX colidam sem duplicar RAM);
2. **`BoxCollider`s orientados lidos de JSON** (gerados pelo Blender no momento da construção) para postes, troncos, mobiliário, cercas, muros retos e planos de vitrines (`glazing_colliders.json`).

### D) Shader Mobile com Vertex Color `"Col"` (Custo Quase Zero)
O shader padrão `Mobile/Diffuse` da Unity ignora cores de vértice. Crie um shader mínimo compatível com GLES2/GLES3:

```hlsl
Shader "Custom/MobileDiffuseVC"
{
    Properties
    {
        _MainTex ("Base (RGB)", 2D) = "white" {}
        _ColStrength ("Intensidade Vertex Color", Range(0, 1)) = 0.6
    }
    SubShader
    {
        Tags { "RenderType" = "Opaque" "Queue" = "Geometry" }
        LOD 150
        CGPROGRAM
        #pragma surface surf Lambert noforwardadd
        #pragma target 2.0
        sampler2D _MainTex;
        fixed _ColStrength;
        struct Input { float2 uv_MainTex; fixed4 color : COLOR; };
        void surf (Input IN, inout SurfaceOutput o)
        {
            o.Albedo = tex2D(_MainTex, IN.uv_MainTex).rgb
                     * lerp(fixed3(1, 1, 1), IN.color.rgb, _ColStrength);
            o.Alpha = 1.0;
        }
        ENDCG
    }
    Fallback "Mobile/Diffuse"
}
```

### E) Ajustes de Runtime para Android de Entrada (45–60 FPS)
1. **Taxa de quadros**: o Android trava em 30 FPS por padrão na Unity! Defina no boot:
   ```csharp
   QualitySettings.vSyncCount = 0;
   Application.targetFrameRate = 60;
   ```
2. **Sombras em tempo real e escala de resolução**: em GPUs móveis baseadas em tiles (*PowerVR / Mali* de entrada), sombras em tempo real a longa distância são o maior gargalo (5–9 ms/quadro). Reduzir `QualitySettings.shadowDistance` para **`12 m`** e aplicar escala de renderização **`0.75`** no Android costuma recuperar +10 a +20 FPS com impacto visual mínimo.
3. **Física de veículos**: desative deformação de malha vértice-a-vértice (*mesh deformation*) em tempo real em celulares de entrada, pois trava o frame por 1–2 segundos a cada colisão.

---

## 4. Benchmark Genérico no Aparelho via ADB

Sempre valide em um dispositivo físico real (emulador não representa banda de GPU mobile).

```bash
# 1. Conferir dispositivo conectado (substitua <PACKAGE_NAME> pelo seu pacote)
adb devices

# 2. Instalar APK de teste sobrescrevendo versão anterior
adb install -r build/MyMobileMap.apk

# 3. Iniciar app e acompanhar logs do seu script de benchmark
adb logcat -c
adb shell am start -n <PACKAGE_NAME>/com.unity3d.player.UnityPlayerActivity
adb logcat -s Unity

# 4. Medir uso de memória (PSS / Native / Graphics)
adb shell dumpsys meminfo <PACKAGE_NAME>

# 5. Medir estatísticas de quadros (frametime / jank)
adb shell dumpsys gfxinfo <PACKAGE_NAME> framestats

# 6. Conferir temperatura da bateria antes da medição (valor em décimos de °C, ex.: 360 = 36,0 °C)
adb shell dumpsys battery | grep temperature
```

### Cuidados críticos de medição (evite falso diagnóstico)
- **Temperatura (thermal throttling)**: meça sempre com o aparelho abaixo de **39 °C** e bateria acima de **20%**. Um aparelho a 43 °C pode derrubar 10–15 FPS sem nenhuma mudança no mapa.
- **Nunca rode `adb exec-out screencap` durante a janela de cálculo de FPS**: capturar a tela bloqueia o compositor do Android e derruba a média artificialmente. Capture screenshots em uma passada separada.
- **Estabilidade do cabo USB**: se o cabo oscilar e abrir o popup MTP do sistema sobre o app, descarte a rodada.
