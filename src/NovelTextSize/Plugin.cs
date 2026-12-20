using System;
using System.Collections.Generic;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using TMPro;
using UnityEngine;

namespace NovelTextSize;

[BepInPlugin("local.noveltextsize", "NovelTextSize", "1.3.1")]
public class Plugin : BasePlugin
{
    internal static ManualLogSource Logger;
    internal static ConfigEntry<bool> Enabled;
    internal static ConfigEntry<float> FontSize;
    internal static ConfigEntry<float> KerningPx;
    internal static ConfigEntry<float> SpaceWidthPx;
    internal static ConfigEntry<float> MinCharWidthPx;
    internal static ConfigEntry<float> MaxLineWidthPx;
    internal static ConfigEntry<float> LineHeightPx;
    internal static ConfigEntry<float> StartXPx;
    internal static ConfigEntry<float> TopYPx;

    private Harmony _harmony;
    private static bool _loggedDiag;
    private static int _lastBoxN;
    private static int _lastBoxRows;
    private static float _lastBoxStartX, _lastBoxTopY, _lastBoxEndX, _lastBoxEndY;
    private static string _lastBoxFirst = "", _lastBoxLast = "";
    private static int _boxLogCount;

    public override void Load()
    {
        Logger = Log;
        Enabled = Config.Bind("General", "Enabled", true, "Enable proportional English layout for novel dialogue");
        FontSize = Config.Bind("NovelText", "FontSize", 32f, "Font size for spawned dialogue letters (0 = leave at game default 36)");
        KerningPx = Config.Bind("NovelText", "KerningPx", 2.5f, "Extra horizontal gap between consecutive letters (pixels)");
        SpaceWidthPx = Config.Bind("NovelText", "SpaceWidthPx", 13f, "Width of a space character (pixels)");
        MinCharWidthPx = Config.Bind("NovelText", "MinCharWidthPx", 18f, "Minimum advance width for narrow punctuation/letters");
        MaxLineWidthPx = Config.Bind("NovelText", "MaxLineWidthPx", 1350f, "Word-wrap width in pixels (replaces game's ~30-char grid wrap)");
        LineHeightPx = Config.Bind("NovelText", "LineHeightPx", 42f, "Vertical step between wrapped lines (pixels)");
        StartXPx = Config.Bind("NovelText", "StartXPx", -694f, "Fixed left X origin inside MessageArea (prevents feedback drift)");
        TopYPx = Config.Bind("NovelText", "TopYPx", 42f, "Fixed top Y origin inside MessageArea (prevents feedback drift)");

        _harmony = new Harmony("local.noveltextsize");
        _harmony.PatchAll(typeof(NovelLayoutPatch));
        Logger.LogInfo($"NovelTextSize 1.3.0 loaded (FontSize={FontSize.Value}, MaxLineWidth={MaxLineWidthPx.Value}, LineHeight={LineHeightPx.Value}, Origin=({StartXPx.Value},{TopYPx.Value}))");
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

            // Sort strictly by sibling index within the single text parent
            letters.Sort((a, b) => a.idx.CompareTo(b.idx));

            // Fixed origin inside MessageArea (fixes exponential Y/X drift across text boxes)
            float startX = StartXPx.Value;
            float topY = TopYPx.Value;

            // Clamp against obviously unpositioned letters; log first pack for verification
            if (!_loggedDiag && letters.Count >= 20)
            {
                _loggedDiag = true;
                var info = $"DIAG parents={byParent.Count} total={all.Length} | ";
                foreach (var kv in byParent)
                {
                    float minX = kv.Value[0].x, maxX = kv.Value[0].x, minY = kv.Value[0].y, maxY = kv.Value[0].y;
                    foreach (var it in kv.Value)
                    {
                        if (it.x < minX) minX = it.x;
                        if (it.x > maxX) maxX = it.x;
                        if (it.y < minY) minY = it.y;
                        if (it.y > maxY) maxY = it.y;
                    }
                    info += $"[{kv.Value[0].pname}: n={kv.Value.Count} x={minX:F0}..{maxX:F0} y={minY:F0}..{maxY:F0}] ";
                }
                Logger?.LogInfo(info);
                var s = $"DIAG letters (first 6): ";
                for (int k = 0; k < Math.Min(6, letters.Count); k++)
                    s += $"[{letters[k].idx}:'{letters[k].tmp.text}'@{letters[k].x:F0},{letters[k].y:F0},w={letters[k].adv:F1}] ";
                Logger?.LogInfo(s);
            }

            // Re-flow cleanly with word-boundary wrap at MaxLineWidthPx
            float maxW = MaxLineWidthPx.Value > 0f ? MaxLineWidthPx.Value : 1200f;
            float lineH = LineHeightPx.Value > 0f ? LineHeightPx.Value : 46f;
            float curX = startX;
            int row = 0;

            for (int i = 0; i < letters.Count; i++)
            {
                var l = letters[i];
                bool isSpace = l.tmp.text == " " || l.tmp.text == "\u3000";

                // Look ahead to end of word when starting a non-space char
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

            // Detect new text box (letter count dropped) -> flush summary of previous box
            if (letters.Count < _lastBoxN && _lastBoxN >= 2 && _boxLogCount < 20)
            {
                _boxLogCount++;
                Logger?.LogInfo($"BOX#{_boxLogCount} n={_lastBoxN} rows={_lastBoxRows} start=({_lastBoxStartX:F0},{_lastBoxTopY:F0}) end=({_lastBoxEndX:F0},{_lastBoxEndY:F0}) first='{_lastBoxFirst}' last='{_lastBoxLast}'");
            }
            _lastBoxN = letters.Count;
            _lastBoxRows = row + 1;
            _lastBoxStartX = startX;
            _lastBoxTopY = topY;
            _lastBoxEndX = curX;
            _lastBoxEndY = topY - row * lineH;
            _lastBoxFirst = letters[0].tmp.text;
            _lastBoxLast = letters[letters.Count - 1].tmp.text;
        }
        catch (Exception ex)
        {
            Logger?.LogWarning($"PackContainer failed: {ex.Message}");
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
            if (!Plugin.Enabled.Value || __instance == null) return;
            var n = __instance.gameObject?.name;
            if (n == null || n.IndexOf("Name", StringComparison.OrdinalIgnoreCase) >= 0) return;
            if (n.IndexOf("Sample_M_Text", StringComparison.OrdinalIgnoreCase) >= 0) return;
            var area = Plugin.FindMessageArea(__instance.transform);
            if (area != null)
                Plugin.PackContainer(area);
        }
        catch { }
    }
}
