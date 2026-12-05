// Template genérico de Importador Unity Editor para Mapas 3D Mobile (Blender FBX -> Unity).
// Coloque este arquivo em: Assets/Editor/MobileMapImporterTemplate.cs
//
// Recursos incluídos:
//   1. Configuração automática de LODGroup de 3 níveis (_LOD0 / _LOD1 / _LOD2) com escala
//      ajustável de distância para chunks grandes de props (`PropsLodScale`).
//   2. Marcação de StaticEditorFlags (BatchingStatic | OccludeeStatic | OccluderStatic).
//   3. Colisores corretos para mobile:
//        - MeshCollider estático no chão/terrenos (`Ground_*` e `*_Terrain`) + bakeCollisionMeshes = true
//        - BoxColliders orientados lidos de JSON (conversão exata Blender Z-up -> Unity Y-up + âncora)
//        - NUNCA aplica BoxCollider AABB automático em terrenos ou prédios com recuo/marquise.
//   4. Suporte opcional a shader leve com Vertex Color ("Col"): `Custom/MobileDiffuseVC`.
//
// Todos os caminhos abaixo são relativos à raiz do projeto Unity (ou configuráveis no menu).

using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class MobileMapImporterTemplate
{
    // Ajuste estes caminhos relativos para a estrutura do seu projeto
    private const string AssetMapRoot = "Assets/MobileMap";
    private const string AssetFbxPath = "Assets/MobileMap/city_map_chunks.fbx";
    private const string AssetMaterialsDir = "Assets/MobileMap/Materials";
    private const string AssetTexturesDir = "Assets/MobileMap/Textures";
    private const string SceneOutputPath = "Assets/Scenes/MobileMapScene.unity";

    // Pasta externa opcional com JSONs de colisores gerados pelo Blender (relativa à raiz do projeto Unity)
    private const string CollidersJsonDir = "../docs/colliders";

    // Multiplica os limiares de tela dos LODGroups de chunks de props (~80–100 m),
    // evitando que o LOD0 dos props fique ativo até ~500 m de distância.
    private const float PropsLodScale = 4.0f;

    // Intensidade padrão do Vertex Color ("Col") em shaders MobileDiffuseVC
    private const float DefaultVertexColorStrength = 0.60f;
    private const string VertexColorShaderName = "Custom/MobileDiffuseVC";

    [Serializable]
    private class ColliderAnchor
    {
        public string @object;
        public float[] blender_bounds_min;
        public float[] blender_bounds_max;
    }

    [Serializable]
    private class ColliderBoxEntry
    {
        public string name;
        public float[] center;   // [bx, by, bz] em coordenadas de mundo do Blender
        public float[] size;     // [sx, sy, sz] em metros do Blender
        public float[] local_y;  // [fx, fy] vetor horizontal de orientação no Blender (opcional)
    }

    [Serializable]
    private class ColliderSpecJson
    {
        public ColliderAnchor anchor;
        public ColliderBoxEntry[] boxes;
    }

    private struct LodTriplet
    {
        public GameObject Lod0;
        public GameObject Lod1;
        public GameObject Lod2;
    }

    [MenuItem("MobileMap/Importar FBX e Montar Cena Otimizada")]
    public static void BuildOptimizedMapScene()
    {
        ConfigureFbxImporter(AssetFbxPath);
        ConfigureMobileTextures(AssetTexturesDir);
        AssetDatabase.Refresh();

        var fbxPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(AssetFbxPath);
        if (fbxPrefab == null)
        {
            Debug.LogError($"[MobileMap] FBX não encontrado em: {AssetFbxPath}");
            return;
        }

        Scene scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
        var mapRoot = (GameObject)PrefabUtility.InstantiatePrefab(fbxPrefab);
        mapRoot.name = "Map_Root";
        PrefabUtility.UnpackPrefabInstance(mapRoot, PrefabUnpackMode.Completely, InteractionMode.AutomatedAction);

        StaticEditorFlags staticFlags = StaticEditorFlags.BatchingStatic
                                      | StaticEditorFlags.OccludeeStatic
                                      | StaticEditorFlags.OccluderStatic;

        int lodGroupCount = SetupThreeLevelLodGroups(mapRoot, staticFlags);
        int groundColliderCount = SetupStaticGroundMeshColliders(mapRoot);
        int jsonBoxCount = SetupAllJsonBoxColliders(mapRoot, CollidersJsonDir, staticFlags);

        // Pré-assa malhas de colisão no build para funcionar com FBX não-Read/Write (economiza RAM no Android)
        PlayerSettings.bakeCollisionMeshes = true;

        ApplyOptionalVertexColorMaterials(mapRoot);

        Directory.CreateDirectory(Path.GetDirectoryName(SceneOutputPath) ?? "Assets/Scenes");
        EditorSceneManager.SaveScene(scene, SceneOutputPath);
        AssetDatabase.SaveAssets();

        Debug.Log(
            $"[MobileMap] Cena pronta em {SceneOutputPath} | " +
            $"LODGroups={lodGroupCount} | GroundMeshColliders={groundColliderCount} | JsonBoxColliders={jsonBoxCount}"
        );
    }

    private static void ConfigureFbxImporter(string fbxPath)
    {
        var importer = AssetImporter.GetAtPath(fbxPath) as ModelImporter;
        if (importer == null) return;

        importer.globalScale = 1.0f;
        importer.useFileScale = true;
        importer.isReadable = false; // Economiza metade da memória de malha no mobile
        importer.meshCompression = ModelImporterMeshCompression.Medium;
        importer.importAnimation = false;
        importer.importBlendShapes = false;
        importer.importCameras = false;
        importer.importLights = false;
        importer.addCollider = false; // Colisores são configurados explicitamente abaixo
        importer.materialImportMode = ModelImporterMaterialImportMode.ImportStandard;
        importer.SaveAndReimport();
    }

    private static void ConfigureMobileTextures(string texFolder)
    {
        if (!AssetDatabase.IsValidFolder(texFolder)) return;
        string[] guids = AssetDatabase.FindAssets("t:Texture2D", new[] { texFolder });
        foreach (string guid in guids)
        {
            string path = AssetDatabase.GUIDToAssetPath(guid);
            var ti = AssetImporter.GetAtPath(path) as TextureImporter;
            if (ti == null) continue;

            ti.mipmapEnabled = true;
            ti.streamingMipmaps = true;
            ti.anisoLevel = 2;
            ti.maxTextureSize = 2048;
            ti.textureCompression = TextureImporterCompression.Compressed;

            var androidSettings = ti.GetPlatformTextureSettings("Android");
            androidSettings.overridden = true;
            androidSettings.maxTextureSize = 2048;
            androidSettings.format = ti.DoesSourceTextureHaveAlpha()
                ? TextureImporterFormat.ASTC_6x6
                : TextureImporterFormat.ASTC_6x6;
            ti.SetPlatformTextureSettings(androidSettings);
            ti.SaveAndReimport();
        }
    }

    private static int SetupThreeLevelLodGroups(GameObject mapRoot, StaticEditorFlags staticFlags)
    {
        var lodMap = new Dictionary<string, LodTriplet>();
        var directChildren = new List<Transform>();
        foreach (Transform child in mapRoot.transform)
        {
            directChildren.Add(child);
        }

        foreach (Transform child in directChildren)
        {
            GameObjectUtility.SetStaticEditorFlags(child.gameObject, staticFlags);
            string n = child.name;
            if (n.EndsWith("_LOD0") || n.EndsWith("_LOD1") || n.EndsWith("_LOD2"))
            {
                string baseKey = n.Substring(0, n.Length - 5);
                lodMap.TryGetValue(baseKey, out LodTriplet entry);
                if (n.EndsWith("_LOD0")) entry.Lod0 = child.gameObject;
                else if (n.EndsWith("_LOD1")) entry.Lod1 = child.gameObject;
                else entry.Lod2 = child.gameObject;
                lodMap[baseKey] = entry;
            }
        }

        foreach (var kv in lodMap)
        {
            var groupGo = new GameObject(kv.Key);
            groupGo.transform.SetParent(mapRoot.transform, false);
            GameObjectUtility.SetStaticEditorFlags(groupGo, staticFlags);

            var lg = groupGo.AddComponent<LODGroup>();
            bool isPropsChunk = kv.Key.IndexOf("Props", StringComparison.OrdinalIgnoreCase) >= 0;
            float scale = isPropsChunk ? PropsLodScale : 1.0f;

            var lods = new List<LOD>();
            if (kv.Value.Lod0 != null)
            {
                kv.Value.Lod0.transform.SetParent(groupGo.transform, true);
                GameObjectUtility.SetStaticEditorFlags(kv.Value.Lod0, staticFlags);
                float t0 = Mathf.Min(0.95f, (isPropsChunk ? 0.16f : 0.18f) * scale);
                var r0 = kv.Value.Lod0.GetComponent<Renderer>();
                if (r0 != null) lods.Add(new LOD(t0, new[] { r0 }));
            }
            if (kv.Value.Lod1 != null)
            {
                kv.Value.Lod1.transform.SetParent(groupGo.transform, true);
                GameObjectUtility.SetStaticEditorFlags(kv.Value.Lod1, staticFlags);
                float t1 = Mathf.Min(0.95f, (isPropsChunk ? 0.055f : 0.06f) * scale);
                var r1 = kv.Value.Lod1.GetComponent<Renderer>();
                if (r1 != null) lods.Add(new LOD(t1, new[] { r1 }));
            }
            if (kv.Value.Lod2 != null)
            {
                kv.Value.Lod2.transform.SetParent(groupGo.transform, true);
                GameObjectUtility.SetStaticEditorFlags(kv.Value.Lod2, staticFlags);
                float t2 = Mathf.Min(0.95f, (isPropsChunk ? 0.012f : 0.015f) * scale);
                var r2 = kv.Value.Lod2.GetComponent<Renderer>();
                if (r2 != null) lods.Add(new LOD(t2, new[] { r2 }));
            }

            if (lods.Count > 0)
            {
                lg.SetLODs(lods.ToArray());
                lg.RecalculateBounds();
            }
        }
        return lodMap.Count;
    }

    private static int SetupStaticGroundMeshColliders(GameObject mapRoot)
    {
        // IMPORTANTE: use MeshCollider na malha real para chão/terrenos/estacionamentos.
        // Nunca use BoxCollider AABB automático em terreno ou prédio com recuo/marquise!
        int count = 0;
        foreach (Transform tr in mapRoot.GetComponentsInChildren<Transform>(true))
        {
            bool isGround = tr.name.StartsWith("Ground_", StringComparison.OrdinalIgnoreCase)
                         || tr.name.EndsWith("_Terrain", StringComparison.OrdinalIgnoreCase)
                         || tr.name.EndsWith("_Terreno", StringComparison.OrdinalIgnoreCase);
            if (!isGround) continue;

            var mf = tr.GetComponent<MeshFilter>();
            if (mf == null || mf.sharedMesh == null) continue;

            var mc = tr.GetComponent<MeshCollider>();
            if (mc == null) mc = tr.gameObject.AddComponent<MeshCollider>();
            mc.sharedMesh = mf.sharedMesh;
            count++;
        }
        return count;
    }

    private static int SetupAllJsonBoxColliders(GameObject mapRoot, string jsonDir, StaticEditorFlags staticFlags)
    {
        if (!Directory.Exists(jsonDir)) return 0;
        int totalBoxes = 0;
        foreach (string jsonFile in Directory.GetFiles(jsonDir, "*_colliders.json"))
        {
            string parentName = Path.GetFileNameWithoutExtension(jsonFile);
            totalBoxes += SetupJsonBoxColliders(mapRoot, jsonFile, parentName, staticFlags);
        }
        return totalBoxes;
    }

    private static int SetupJsonBoxColliders(
        GameObject mapRoot,
        string jsonPath,
        string parentName,
        StaticEditorFlags staticFlags)
    {
        var spec = JsonUtility.FromJson<ColliderSpecJson>(File.ReadAllText(jsonPath));
        if (spec == null || spec.boxes == null || spec.boxes.Length == 0) return 0;

        // Calibração por âncora: garante zero deriva mesmo se Map_Root for deslocado
        Vector3 anchorOffset = Vector3.zero;
        if (spec.anchor != null && !string.IsNullOrEmpty(spec.anchor.@object))
        {
            var anchorGo = GameObject.Find(spec.anchor.@object);
            var anchorMr = anchorGo != null ? anchorGo.GetComponent<MeshRenderer>() : null;
            if (anchorMr != null && spec.anchor.blender_bounds_min != null && spec.anchor.blender_bounds_max != null)
            {
                float[] bmin = spec.anchor.blender_bounds_min;
                float[] bmax = spec.anchor.blender_bounds_max;
                Vector3 expectedUnityCenter = new Vector3(
                    -0.5f * (bmin[0] + bmax[0]),
                     0.5f * (bmin[2] + bmax[2]),
                    -0.5f * (bmin[1] + bmax[1])
                );
                anchorOffset = anchorMr.bounds.center - expectedUnityCenter;
            }
        }

        var parent = new GameObject(parentName);
        parent.transform.SetParent(mapRoot.transform, false);
        GameObjectUtility.SetStaticEditorFlags(parent, staticFlags);

        int created = 0;
        foreach (var b in spec.boxes)
        {
            if (b.center == null || b.center.Length < 3 || b.size == null || b.size.Length < 3) continue;

            var colGo = new GameObject(string.IsNullOrEmpty(b.name) ? $"Col_{created}" : b.name);
            colGo.transform.SetParent(parent.transform, false);
            GameObjectUtility.SetStaticEditorFlags(colGo, staticFlags);

            // Conversão exata Blender (bx, by, bz) -> Unity (-bx, bz, -by)
            colGo.transform.position = new Vector3(-b.center[0], b.center[2], -b.center[1]) + anchorOffset;

            if (b.local_y != null && b.local_y.Length >= 2)
            {
                Vector3 fwd = new Vector3(-b.local_y[0], 0f, -b.local_y[1]);
                if (fwd.sqrMagnitude > 1e-6f)
                {
                    colGo.transform.rotation = Quaternion.LookRotation(fwd.normalized, Vector3.up);
                }
            }

            var bc = colGo.AddComponent<BoxCollider>();
            bc.size = new Vector3(Mathf.Abs(b.size[0]), Mathf.Abs(b.size[2]), Mathf.Abs(b.size[1]));
            created++;
        }
        return created;
    }

    private static void ApplyOptionalVertexColorMaterials(GameObject mapRoot)
    {
        Shader vcShader = Shader.Find(VertexColorShaderName);
        if (vcShader == null)
        {
            // Opcional: caso o shader Custom/MobileDiffuseVC não exista no projeto, mantém Mobile/Diffuse
            return;
        }

        if (!AssetDatabase.IsValidFolder(AssetMaterialsDir))
        {
            Directory.CreateDirectory(AssetMaterialsDir);
            AssetDatabase.Refresh();
        }

        foreach (var mr in mapRoot.GetComponentsInChildren<MeshRenderer>(true))
        {
            var mf = mr.GetComponent<MeshFilter>();
            if (mf == null || mf.sharedMesh == null || mf.sharedMesh.colors32.Length == 0) continue;

            var mats = mr.sharedMaterials;
            bool changed = false;
            for (int i = 0; i < mats.Length; i++)
            {
                if (mats[i] == null || mats[i].shader == vcShader) continue;
                string vcMatPath = $"{AssetMaterialsDir}/{mats[i].name}_VC.mat";
                var vcMat = AssetDatabase.LoadAssetAtPath<Material>(vcMatPath);
                if (vcMat == null)
                {
                    vcMat = new Material(vcShader);
                    vcMat.mainTexture = mats[i].mainTexture;
                    if (vcMat.HasProperty("_ColStrength"))
                    {
                        vcMat.SetFloat("_ColStrength", DefaultVertexColorStrength);
                    }
                    AssetDatabase.CreateAsset(vcMat, vcMatPath);
                }
                mats[i] = vcMat;
                changed = true;
            }
            if (changed)
            {
                mr.sharedMaterials = mats;
            }
        }
    }
}
