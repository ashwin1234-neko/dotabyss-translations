using System;
using System.Collections.Generic;
using HarmonyLib;
using Il2CppTMPro;
using MelonLoader;
using UnityEngine;

[assembly: MelonInfo(typeof(NovelTextSizeAndroid.Core), "NovelTextSize", "1.3.1", "dotabyss-en")]
[assembly: MelonGame("EXNOA LLC.", "ドットアビスX for Android")]

namespace NovelTextSizeAndroid;

public class Core : MelonMod
{
    internal static MelonLogger.Instance Logger;
    internal static MelonPreferences_Entry<bool> Enabled;
    internal static MelonPreferences_Entry<float> FontSize;
    internal static MelonPreferences_Entry<float> KerningPx;
    internal static MelonPreferences_Entry<float> SpaceWidthPx;
    internal static MelonPreferences_Entry<float> MinCharWidthPx;
    internal static MelonPreferences_Entry<float> MaxLineWidthPx;
    internal static MelonPreferences_Entry<float> LineHeightPx;
    internal static MelonPreferences_Entry<float> StartXPx;
    internal static MelonPreferences_Entry<float> TopYPx;

    private static bool _loggedDiag;

    public override void OnInitializeMelon()
    {
        Logger = LoggerInstance;
        var cat = MelonPreferences.CreateCategory("NovelTextSize");
        Enabled = cat.CreateEntry("Enabled", true, "Enable proportional English layout for novel dialogue");
        FontSize = cat.CreateEntry("FontSize", 32f, "Font size for spawned dialogue letters (0 = leave at game default 36)");
        KerningPx = cat.CreateEntry("KerningPx", 2.5f, "Extra horizontal gap between consecutive letters (pixels)");
        SpaceWidthPx = cat.CreateEntry("SpaceWidthPx", 13f, "Width of a space character (pixels)");
        MinCharWidthPx = cat.CreateEntry("MinCharWidthPx", 10f, "Minimum advance width for narrow punctuation/letters");
        MaxLineWidthPx = cat.CreateEntry("MaxLineWidthPx", 1350f, "Word-wrap width in pixels");
        LineHeightPx = cat.CreateEntry("LineHeightPx", 42f, "Vertical step between wrapped lines (pixels)");
        StartXPx = cat.CreateEntry("StartXPx", -694f, "Fixed left X origin inside MessageArea");
        TopYPx = cat.CreateEntry("TopYPx", 42f, "Fixed top Y origin inside MessageArea");

        var harmony = new HarmonyLib.Harmony("local.noveltextsize.android");
        harmony.PatchAll(typeof(NovelLayoutPatch));
        Logger.Msg($"NovelTextSize 1.3.1 (Android) loaded (FontSize={FontSize.Value}, MaxLineWidth={MaxLineWidthPx.Value}, LineHeight={LineHeightPx.Value}, Origin=({StartXPx.Value},{TopYPx.Value}))");
    }

    internal static Transform FindMessageArea(Transform tr)
    {
        int depth = 0;
        while (tr != null && depth++ < 6)
        {
            var n = tr.name;
            if (n != null && n.IndexOf("MessageArea", StringComparison.OrdinalIgnoreCase) >= 0)
                return tr;
            tr = tr.parent;
        }
        return null;
    }

    internal static void PackContainer(Transform messageArea)
    {
        if (!Enabled.Value || messageArea == null) return;
        try
        {
            var all = messageArea.GetComponentsInChildren<TMP_Text>(false);
            if (all == null || all.Length == 0) return;

            var byParent = new Dictionary<int, List<(TMP_Text tmp, RectTransform rt, int idx, float x, float y, float adv, string pname)>>();
            foreach (var t in all)
            {
                if (t == null || t.gameObject == null) continue;
                var n = t.gameObject.name;
                if (n == null) continue;
                if (n.IndexOf("Name", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                if (n.IndexOf("Sample_M_Text", StringComparison.OrdinalIgnoreCase) >= 0) continue;

                var rt = t.rectTransform;
                if (rt == null) continue;

                var txt = t.text;
                if (string.IsNullOrEmpty(txt) || txt.Length > 2) continue;

                if (FontSize.Value > 0f)
                {
                    t.enableAutoSizing = false;
                    t.fontSize = FontSize.Value;
                }
                t.horizontalAlignment = HorizontalAlignmentOptions.Left;

                float adv;
                if (txt == " " || txt == "\u3000")
                    adv = SpaceWidthPx.Value;
                else
                    adv = Math.Max(MinCharWidthPx.Value, t.preferredWidth) + KerningPx.Value;

                var p = rt.anchoredPosition;
                var par = t.transform.parent;
                int pid = par != null ? par.GetInstanceID() : 0;
                if (!byParent.TryGetValue(pid, out var list))
                {
                    list = new List<(TMP_Text, RectTransform, int, float, float, float, string)>();
                    byParent[pid] = list;
                }
                list.Add((t, rt, t.transform.GetSiblingIndex(), p.x, p.y, adv, par != null ? par.name : "null"));
            }

            List<(TMP_Text tmp, RectTransform rt, int idx, float x, float y, float adv, string pname)> letters = null;
            foreach (var kv in byParent)
            {
                if (letters == null || kv.Value.Count > letters.Count)
                    letters = kv.Value;
            }
            if (letters == null || letters.Count < 2) return;

            letters.Sort((a, b) => a.idx.CompareTo(b.idx));

            float startX = StartXPx.Value;
            float topY = TopYPx.Value;

            if (!_loggedDiag && letters.Count >= 20)
            {
                _loggedDiag = true;
                Logger?.Msg($"DIAG parent={letters[0].pname} parents={byParent.Count} n={letters.Count} origin=({startX:F0},{topY:F0})");
            }

            float maxW = MaxLineWidthPx.Value > 0f ? MaxLineWidthPx.Value : 1350f;
            float lineH = LineHeightPx.Value > 0f ? LineHeightPx.Value : 42f;
            float curX = startX;
            int row = 0;

            for (int i = 0; i < letters.Count; i++)
            {
                var l = letters[i];
                bool isSpace = l.tmp.text == " " || l.tmp.text == "\u3000";

                if (!isSpace && curX > startX)
                {
                    float wordW = 0f;
                    for (int j = i; j < letters.Count; j++)
                    {
                        if (letters[j].tmp.text == " " || letters[j].tmp.text == "\u3000") break;
                        wordW += letters[j].adv;
                    }
                    if ((curX - startX) + wordW > maxW)
                    {
                        row++;
                        curX = startX;
                    }
                }

                l.rt.anchoredPosition = new Vector2(curX, topY - row * lineH);
                curX += l.adv;
            }
        }
        catch (Exception ex)
        {
            Logger?.Warning($"PackContainer failed: {ex.Message}");
        }
    }
}

[HarmonyPatch]
internal static class NovelLayoutPatch
{
    [HarmonyPostfix]
    [HarmonyPatch(typeof(TextMeshProUGUI), nameof(TextMeshProUGUI.OnEnable))]
    private static void PostTmpEnable(TextMeshProUGUI __instance)
    {
        try
        {
            if (!Core.Enabled.Value || __instance == null) return;
            var n = __instance.gameObject?.name;
            if (n == null || n.IndexOf("Name", StringComparison.OrdinalIgnoreCase) >= 0) return;
            if (n.IndexOf("Sample_M_Text", StringComparison.OrdinalIgnoreCase) >= 0) return;
            var area = Core.FindMessageArea(__instance.transform);
            if (area != null)
                Core.PackContainer(area);
        }
        catch { }
    }
}
