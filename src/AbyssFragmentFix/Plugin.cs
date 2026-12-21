using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using TMPro;

namespace AbyssFragmentFix;

[BepInPlugin("local.abyssfragmentfix", "AbyssFragmentFix", "1.0.0")]
public class Plugin : BasePlugin
{
    internal static ManualLogSource Logger;
    private static bool _writing;

    private static readonly Regex ColorTag = new("(<color=[^>]*>|</color>)", RegexOptions.Compiled);
    private static readonly Regex KanaOrKanji = new(@"[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF]", RegexOptions.Compiled);

    private static readonly Dictionary<string, string> Glossary = new()
    {
        ["アビスコード獲得"] = "Get Abyss Code",
        ["アイテム獲得"] = "Get Item",
        ["アイテム消費"] = "Spend Item",
        ["鍵消費"] = "Use Key",
        ["アビスコード変換"] = "Convert Abyss Code",
        ["ナゾの鍵"] = "Mystery Key",
        ["紋章：衝撃"] = "Emblem: Impact",
        ["紋章：情熱"] = "Emblem: Passion",
        ["【覚醒効果】"] = "[Awaken Effect]",
        ["覚醒効果"] = "Awaken Effect",
    };

    private static readonly Dictionary<string, string> CodeNames = new()
    {
        ["インパクト"] = "Impact",
        ["ラッシュ"] = "Rush",
        ["セーフ"] = "Safe",
        ["リスク"] = "Risk",
    };

    private static readonly (Regex rx, Func<Match, string> build)[] Rules =
    {
        (new Regex(@"^アビスコイン(\d+)個?獲得$", RegexOptions.Compiled), m => $"Get {m.Groups[1].Value} Abyss Coins"),
        (new Regex(@"^アビスコイン(\d+)個消費$", RegexOptions.Compiled), m => $"Spend {m.Groups[1].Value} Abyss Coins"),
        (new Regex(@"^HP(\d+)%回復$", RegexOptions.Compiled),            m => $"HP +{m.Groups[1].Value}%"),
        (new Regex(@"^HP(\d+)%減少$", RegexOptions.Compiled),            m => $"HP -{m.Groups[1].Value}%"),
        (new Regex(@"^浸食率([+-]?\d+)(上昇|増加)$", RegexOptions.Compiled), m => $"Erosion % +{m.Groups[1].Value}"),
        (new Regex(@"^浸食率([+-]?\d+)減少$", RegexOptions.Compiled),     m => $"Erosion % -{m.Groups[1].Value}"),
        (new Regex(@"^ナゾの鍵(\d+)個獲得$", RegexOptions.Compiled),     m => $"Get {m.Groups[1].Value} Mystery Keys"),
        (new Regex(@"^ナゾの鍵(\d+)個消費$", RegexOptions.Compiled),     m => $"Use {m.Groups[1].Value} Mystery Keys"),
        (new Regex(@"^侵食([+-]?\d+)$", RegexOptions.Compiled),          m => $"Erosion {m.Groups[1].Value}"),
        (new Regex(@"^(インパクト|ラッシュ|セーフ|リスク)コード系統の恩恵ゲージが$", RegexOptions.Compiled), m => CodeNames[m.Groups[1].Value] + " Code Blessing Gauge "),
        (new Regex(@"^し、(インパクト|ラッシュ|セーフ|リスク)コード系統の恩恵ゲージが$", RegexOptions.Compiled), m => ", " + CodeNames[m.Groups[1].Value] + " Code Blessing Gauge "),
        (new Regex(@"^(\d+)減少$", RegexOptions.Compiled),               m => $"-{m.Groups[1].Value}"),
        (new Regex(@"^(\d+)上昇$", RegexOptions.Compiled),               m => $"+{m.Groups[1].Value}"),
    };

    public override void Load()
    {
        Logger = Log;
        var h = new Harmony("local.abyssfragmentfix");
        int ok = 0, fail = 0;

        void Patch(string name, System.Reflection.MethodBase target, string postfix)
        {
            if (target == null) { fail++; Logger.LogWarning($"missing target: {name}"); return; }
            try { h.Patch(target, postfix: new HarmonyMethod(typeof(Plugin), postfix)); ok++; }
            catch (Exception ex) { fail++; Logger.LogWarning($"patch failed [{name}]: {ex.Message}"); }
        }

        Patch("TMP.set_text", AccessTools.PropertySetter(typeof(TMP_Text), "text"), nameof(PostTmpText));
        Patch("TMP.SetText_str", AccessTools.Method(typeof(TMP_Text), "SetText", new[] { typeof(string) }), nameof(PostTmpText));
        Patch("TMPUGUI.OnEnable", AccessTools.Method(typeof(TextMeshProUGUI), "OnEnable"), nameof(PostTmpEnable));

        Logger.LogInfo($"AbyssFragmentFix 1.0.0 loaded: {ok} ok, {fail} failed");
    }

    public static void PostTmpText(TMP_Text __instance) => Handle(__instance);
    public static void PostTmpEnable(TextMeshProUGUI __instance) => Handle(__instance);

    private static void Handle(TMP_Text tmp)
    {
        if (_writing || tmp == null) return;
        try
        {
            var text = tmp.text;
            if (string.IsNullOrEmpty(text) || text.IndexOf('<') < 0) return;
            if (!KanaOrKanji.IsMatch(text)) return;

            if (!TryTranslate(text, out var en)) return;
            _writing = true;
            try { tmp.text = en; }
            finally { _writing = false; }
        }
        catch { }
    }

    private static bool TryTranslate(string text, out string result)
    {
        result = null;
        var sb = new StringBuilder();
        foreach (var part in ColorTag.Split(text))
        {
            if (part.Length == 0) continue;
            if (part.StartsWith("<")) { sb.Append(part); continue; }
            if (!TryFragment(part, out var en)) return false;
            sb.Append(en);
        }
        var built = sb.ToString();
        if (built == text) return false;
        result = built;
        return true;
    }

    private static bool TryFragment(string fragment, out string result)
    {
        var core = fragment.Trim().Replace('％', '%');
        result = fragment;
        if (core.Length == 0) return true;
        if (Glossary.TryGetValue(core, out var en))
        {
            result = fragment.Replace(fragment.Trim(), en);
            return true;
        }
        foreach (var (rx, build) in Rules)
        {
            var m = rx.Match(core);
            if (m.Success)
            {
                result = fragment.Replace(fragment.Trim(), build(m));
                return true;
            }
        }
        return !KanaOrKanji.IsMatch(core);
    }
}
