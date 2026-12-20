using System;
using System.Collections.Generic;
using HarmonyLib;
using Il2CppTMPro;
using MelonLoader;
using UnityEngine;

[assembly: MelonInfo(typeof(NovelTextSizeAndroid.Core), "NovelTextSize", "1.3.3", "dotabyss-en")]
[assembly: MelonGame("EXNOA LLC.", "ドットアビスX for Android")]
[assembly: HarmonyDontPatchAll]

namespace NovelTextSizeAndroid;

public class Core : MelonMod
{
    internal static MelonLogger.Instance Logger;
    internal static bool Enabled = true;
    internal static float FontSize = 32f;
    internal static float KerningPx = 2.5f;
    internal static float SpaceWidthPx = 13f;
    internal static float MinCharWidthPx = 10f;
    internal static float MaxLineWidthPx = 1350f;
    internal static float LineHeightPx = 42f;
    internal static float StartXPx = -694f;
    internal static float TopYPx = 42f;

    private static bool _loggedDiag;

    public override void OnInitializeMelon()
    {
        Logger = LoggerInstance;
        var h = new HarmonyLib.Harmony("local.noveltextsize.android");
        int ok = 0, fail = 0;

        void Patch(string name, System.Reflection.MethodBase target, string postfix)
        {
            if (target == null) { fail++; Logger.Warning($"[NovelTextSize] missing target: {name}"); return; }
            try { h.Patch(target, postfix: new HarmonyMethod(typeof(Core), postfix)); ok++; }
            catch (Exception ex) { fail++; Logger.Warning($"[NovelTextSize] patch failed [{name}]: {ex.Message}"); }
        }

        Patch("TMPUGUI.OnEnable", AccessTools.Method(typeof(TextMeshProUGUI), "OnEnable"), nameof(PostTmpEnable));
        Patch("TMP.set_text", AccessTools.PropertySetter(typeof(TMP_Text), "text"), nameof(PostTmpText));
        Patch("TMP.SetText_str", AccessTools.Method(typeof(TMP_Text), "SetText", new[] { typeof(string) }), nameof(PostTmpText));

        Logger.Msg($"NovelTextSize 1.3.3 (Android) loaded: {ok} ok, {fail} failed (FontSize={FontSize}, MaxLineWidth={MaxLineWidthPx}, LineHeight={LineHeightPx}, Origin=({StartXPx},{TopYPx}))");
    }

    public static void PostTmpEnable(TextMeshProUGUI __instance) => Handle(__instance);
    public static void PostTmpText(TMP_Text __instance) => Handle(__instance);

    private static void Handle(TMP_Text tmp)
    {
        try
        {
            if (!Enabled || tmp == null) return;
            var go = tmp.gameObject;
            if (go == null) return;
            var n = go.name;
            if (n == null || n.IndexOf("Name", StringComparison.OrdinalIgnoreCase) >= 0) return;
            if (n.IndexOf("Sample_M_Text", StringComparison.OrdinalIgnoreCase) >= 0) return;
            var area = FindMessageArea(tmp.transform);
            if (area != null)
                PackContainer(area);
        }
        catch (Exception ex)
        {
            Logger?.Warning($"[NovelTextSize] Handle failed: {ex.Message}");
        }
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
        if (!Enabled || messageArea == null) return;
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

                if (FontSize > 0f)
                {
                    t.enableAutoSizing = false;
                    t.fontSize = FontSize;
                }
                t.horizontalAlignment = HorizontalAlignmentOptions.Left;

                float adv;
                if (txt == " " || txt == "\u3000")
                    adv = SpaceWidthPx;
                else
                    adv = Math.Max(MinCharWidthPx, t.preferredWidth) + KerningPx;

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

            float startX = StartXPx;
            float topY = TopYPx;

            if (!_loggedDiag && letters.Count >= 20)
            {
                _loggedDiag = true;
                Logger?.Msg($"[NovelTextSize] DIAG parent={letters[0].pname} parents={byParent.Count} n={letters.Count} origin=({startX:F0},{topY:F0})");
            }

            float maxW = MaxLineWidthPx > 0f ? MaxLineWidthPx : 1350f;
            float lineH = LineHeightPx > 0f ? LineHeightPx : 42f;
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
            Logger?.Warning($"[NovelTextSize] PackContainer failed: {ex.Message}");
        }
    }
}
