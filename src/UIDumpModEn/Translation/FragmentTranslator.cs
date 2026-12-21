using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;

namespace UIDumpMod.Translation
{
    /// <summary>
    /// 碎片级翻译：处理「运行时把多个片段拼成一串」的文本，整串查表永远 miss。
    ///
    /// 典型场景是深渊事件选项按钮：
    ///   "&lt;color=#..&gt;アビスコード獲得&lt;/color&gt;\n&lt;color=#..&gt;HP40%減少&lt;/color&gt;"
    /// 做法：按 color 标签切开 → 每段文本单独翻译 → 标签原样保留 → 重新拼接。
    /// 任意一段含日文却翻不出时整体放弃（宁可报 [LEAK] 也不输出半中半日）。
    /// 数据来源：MasterData m_nether_floor_event_parts 的效果字段 + UI 格式串。
    /// 新的碎片句式加到 Glossary（整段精确匹配）或 Rules（正则）即可。
    /// </summary>
    public static class FragmentTranslator
    {
        private static readonly Regex ColorTag = new Regex("(<color=[^>]*>|</color>)", RegexOptions.Compiled);

        /// <summary>整段精确匹配。</summary>
        private static readonly Dictionary<string, string> Glossary = new Dictionary<string, string>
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

        private static readonly Dictionary<string, string> CodeNames = new Dictionary<string, string>
        {
            ["インパクト"] = "Impact", ["ラッシュ"] = "Rush", ["セーフ"] = "Safe", ["リスク"] = "Risk",
        };

        private static readonly (string jp, string zh)[] Tokens =
        {
            ("探索隊", "Explore Party "), ("レジェンダー", "Legendary "), ("エピック", "Epic "),
            ("コモン", "Common "), ("ランク", "Rank "), ("発見", "found"),
            ("ミレスガルド", "Miresgard"), ("の", " "),
            ("有償アビスジェム", "Paid Abyss Gem"), ("無償アビスジェム", "Free Abyss Gem"),
            ("アビスジェム", "Abyss Gem"),
            ("挑戦回数", "Attempts"), ("討伐可能回数", "Subjugation Limit"),
            ("紋章：", "Emblem: "), ("覚醒効果", "Awaken Effect"),
        };

        private static readonly (Regex rx, Func<Match, string> build)[] Rules =
        {
            (Rx(@"^アビスコイン(\d+)個?獲得$"), m => $"Get {m.Groups[1].Value} Abyss Coins"),
            (Rx(@"^アビスコイン(\d+)個消費$"), m => $"Spend {m.Groups[1].Value} Abyss Coins"),
            (Rx(@"^HP(\d+)%回復$"),            m => $"Restore {m.Groups[1].Value}% HP"),
            (Rx(@"^HP(\d+)%減少$"),            m => $"Lose {m.Groups[1].Value}% HP"),
            (Rx(@"^浸食率([+-]?\d+)(上昇|増加)$"), m => $"Erosion % +{m.Groups[1].Value}"),
            (Rx(@"^浸食率([+-]?\d+)減少$"),     m => $"Erosion % -{m.Groups[1].Value}"),
            (Rx(@"^ナゾの鍵(\d+)個獲得$"),     m => $"Get {m.Groups[1].Value} Mystery Keys"),
            (Rx(@"^ナゾの鍵(\d+)個消費$"),     m => $"Use {m.Groups[1].Value} Mystery Keys"),
            (Rx(@"^侵食([+-]?\d+)$"),          m => $"Erosion {m.Groups[1].Value}"),
            (Rx(@"^(インパクト|ラッシュ|セーフ|リスク)コード系統の恩恵ゲージが$"),   m => CodeNames[m.Groups[1].Value] + " Code Blessing Gauge "),
            (Rx(@"^(インパクト|ラッシュ|セーフ|リスク)コード系統的恩惠槽$"),            m => CodeNames[m.Groups[1].Value] + " Code Blessing Gauge "),
            (Rx(@"^し、(インパクト|ラッシュ|セーフ|リスク)コード系統の恩恵ゲージが$"), m => ", " + CodeNames[m.Groups[1].Value] + " Code Blessing Gauge "),
            (Rx(@"^(\d+)減少$"),               m => $"-{m.Groups[1].Value}"),
            (Rx(@"^(\d+)上昇$"),               m => $"+{m.Groups[1].Value}"),
            (Rx(@"^しました。$"),              _ => "."),
            (Rx("^し、$"),                     _ => ", "),
            (Rx("^,$"),                        _ => ", "),
        };

        private static Regex Rx(string pattern) => new Regex(pattern, RegexOptions.Compiled);

        /// <summary>
        /// 回写前词级清理：把已知日文词换成中文，不做「翻不完整就放弃」的判断。
        /// 用途是模板回填出来的句子——框架已经是中文，只有占位符里带进日文数据。
        /// </summary>
        public static string CleanTokens(string text)
        {
            if (string.IsNullOrEmpty(text)) return text;
            var sb = new StringBuilder();
            foreach (var part in ColorTag.Split(text))
            {
                if (part.Length == 0) { continue; }
                if (part.StartsWith("<")) { sb.Append(part); continue; }
                var seg = part;
                foreach (var (jp, zhTok) in Tokens) seg = seg.Replace(jp, zhTok);
                sb.Append(seg);
            }
            return sb.ToString();
        }

        public static bool TryTranslate(string text, out string result)
        {
            result = null;
            if (text == null || (text.IndexOf('<') < 0 && !JapaneseText.NeedsTranslation(text))) return false;

            var sb = new StringBuilder();
            foreach (var part in ColorTag.Split(text)) // 捕获组 → 标签本身也在结果里
            {
                if (part.Length == 0) continue;
                if (part.StartsWith("<")) { sb.Append(part); continue; }
                if (!TryFragment(part, out var zh)) return false;
                sb.Append(zh);
            }
            var built = sb.ToString();
            if (built == text) return false; // 什么都没翻
            result = built;
            return true;
        }

        /// <summary>
        /// 翻译单个片段：先查词表/规则，都不中时——不含日文的片段（空白/数字/已是中文）原样通过，含日文则失败。
        /// 规则必须先于日文判定：「10上昇」「侵食+3」「,」这类片段不含假名也不含日式字形，
        /// 先判定会被当成「无需翻译」直接漏过去。
        /// </summary>
        private static bool TryFragment(string fragment, out string result)
        {
            // 宽度归一：游戏内半角%与全角％混用（HP20％回復 / HP40%減少 同屏共存），
            // 规则一律按半角%写，这里先归一再匹配。
            var core = fragment.Trim().Replace('％', '%');
            result = fragment;
            if (core.Length == 0) return true;
            if (Glossary.TryGetValue(core, out var zh)) { result = zh; return true; }
            foreach (var (rx, build) in Rules)
            {
                var m = rx.Match(core);
                if (m.Success) { result = build(m); return true; }
            }
            // 词级回退：拼串日志（探索队/阶级/稀有度等残留词）
            var replaced = core;
            foreach (var (jp, zhTok) in Tokens) replaced = replaced.Replace(jp, zhTok);
            if (!ReferenceEquals(replaced, core) && replaced != core && !JapaneseText.NeedsTranslation(replaced))
            {
                result = fragment.Replace(core, replaced);
                return true;
            }
            return !JapaneseText.NeedsTranslation(core);
        }
    }
}
