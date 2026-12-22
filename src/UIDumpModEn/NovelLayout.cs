using System;
using System.Collections.Generic;
using Il2CppTMPro;
using MelonLoader;
using UnityEngine;

namespace UIDumpMod
{
    /// <summary>
    /// Proportional English dialogue layout for Dot Abyss's per-character NovelText grid.
    /// Folded directly into UIDumpModEn so there is no extra mod DLL or duplicate TMP Harmony patches.
    /// </summary>
    public static class NovelLayout
    {
        public static bool Enabled = true;
        public static float FontSize = 32f;
        public static float KerningPx = 2.5f;
        public static float SpaceWidthPx = 13f;
        public static float MinCharWidthPx = 10f;
        public static float MaxLineWidthPx = 1350f;
        public static float LineHeightPx = 42f;
        public static float StartXPx = -694f;
        public static float TopYPx = 42f;

        private static bool _loggedDiag;

        public static void TryPack(TMP_Text tmp)
        {
            if (!Enabled || tmp == null) return;
            try
            {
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
                MelonLogger.Warning($"[NovelLayout] TryPack failed: {ex.Message}");
            }
        }

        private static Transform FindMessageArea(Transform tr)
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

        private static void PackContainer(Transform messageArea)
        {
            var all = messageArea.GetComponentsInChildren<TMP_Text>(false);
            if (all == null || all.Length == 0) return;

            var byParent = new Dictionary<int, List<(TMP_Text tmp, RectTransform rt, int idx, float adv, string pname)>>();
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

                var par = t.transform.parent;
                int pid = par != null ? par.GetInstanceID() : 0;
                if (!byParent.TryGetValue(pid, out var list))
                {
                    list = new List<(TMP_Text, RectTransform, int, float, string)>();
                    byParent[pid] = list;
                }
                list.Add((t, rt, t.transform.GetSiblingIndex(), adv, par != null ? par.name : "null"));
            }

            List<(TMP_Text tmp, RectTransform rt, int idx, float adv, string pname)> letters = null;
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
                MelonLogger.Msg($"[NovelLayout] DIAG parent={letters[0].pname} parents={byParent.Count} n={letters.Count} origin=({startX:F0},{topY:F0})");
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
    }
}
