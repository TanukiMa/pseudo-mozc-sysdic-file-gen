"""Constants and Mozc-aligned default settings for dictionary generation.

Where to adjust defaults:
- System dictionary POS IDs: Update ``DEFAULT_SYSTEM_POS_IDS`` below, or pass
  ``--pos-ids`` / ``--id-def`` at runtime. Note that exact numeric IDs in
  Mozc's ``id.def`` vary across Mozc releases and dictionary builds.
- Cost range: Update ``DEFAULT_COST_MIN`` / ``DEFAULT_COST_MAX`` below, or
  pass ``--cost-min`` / ``--cost-max`` at runtime.
- User dictionary POS labels: Update ``DEFAULT_USER_POS_LABELS`` below, or
  pass ``--user-pos`` at runtime.
"""

# Standard hiragana characters including basic 50-on, voiced/semi-voiced kana,
# and syllabic nasal 'ん'. Small kana and 'ゐ'/'ゑ' are excluded by default so
# generated readings remain natural as IME input keys.
DEFAULT_HIRAGANA_CHARS: str = (
    "あいうえお"
    "かきくけこ"
    "さしすせそ"
    "たちつてと"
    "なにぬねの"
    "はひふへほ"
    "まみむめも"
    "やゆよ"
    "らりるれろ"
    "わをん"
    "がぎぐげご"
    "ざじずぜぞ"
    "だぢづでど"
    "ばびぶべぼ"
    "ぱぴぷぺぽ"
)

# Translation table from hiragana (U+3041..U+3096) to katakana (U+30A1..U+30F6).
_HIRAGANA_RANGE = "".join(chr(cp) for cp in range(0x3041, 0x3097))
_KATAKANA_RANGE = "".join(chr(cp) for cp in range(0x30A1, 0x30F7))
HIRAGANA_TO_KATAKANA: dict[int, int] = str.maketrans(_HIRAGANA_RANGE, _KATAKANA_RANGE)

# Pool of common kanji characters used to assemble dummy kanji surface forms.
# Includes general and medical/scientific-looking characters so large-scale
# dummy entries approximate realistic character widths and codepoints.
DEFAULT_KANJI_CHARS: str = (
    "一二三四五六七八九十百千万上下左右中大小長高新古"
    "人体心頭脳眼耳鼻口歯喉胸腹胃腸肝腎肺骨筋肉血脈"
    "病症疾痛熱炎腫癌菌毒薬剤療治診検検査手術処方"
    "内科外科小児科皮膚科眼科歯科精神神経循環呼吸消化"
    "生化学物理分子細胞組織器官免疫抗体抗原蛋白糖脂"
    "酸塩水気光電熱力圧量度数値率指数標準異常陽陰性"
    "時間年月日前後内外間部分全体構造機能状態変化反応"
    "第一二三種型群系法式器機具材物質製品記録書表図"
    "東京大阪京都病院大学研究所協会機構"
)

# Default Mozc system dictionary POS IDs (left_pos_id, right_pos_id).
# Rationale:
# - (1851, 1851): 名詞,一般 (General noun) — most common category for dictionary entries.
# - (1917, 1917): 名詞,固有名詞,一般 (Proper noun) — simulates drug/brand/facility names.
# - (1847, 1847): 名詞,サ変接続 (Sahen/verbal noun) — simulates clinical/action terms.
# IMPORTANT: Exact IDs depend on the target Mozc version's ``src/data/dictionary_oss/id.def``.
# For exact matching against your Mozc build, pass ``--id-def path/to/id.def`` or ``--pos-ids``.
DEFAULT_SYSTEM_POS_IDS: tuple[tuple[int, int], ...] = (
    (1851, 1851),  # 名詞,一般
    (1917, 1917),  # 名詞,固有名詞,一般
    (1847, 1847),  # 名詞,サ変接続
)

# Default cost range for system dictionary entries.
# Rationale: Typical Mozc system dictionary noun costs sit roughly in the 3000-7000
# range; distributing randomly here tests realistic candidate ranking and pruning
# without forcing entries to always win or always lose against built-in words.
DEFAULT_COST_MIN: int = 3000
DEFAULT_COST_MAX: int = 7000

# Default Mozc user dictionary POS labels.
# Rationale: Standard Japanese POS labels accepted by Mozc's user dictionary
# text import format (reading \t surface_form \t pos \t comment).
DEFAULT_USER_POS_LABELS: tuple[str, ...] = (
    "名詞",
    "固有名詞",
    "短縮よみ",
)

# Representative valid POS labels in Mozc user dictionary text format (used for warnings/validation).
KNOWN_USER_POS_LABELS: frozenset[str] = frozenset(
    {
        "名詞",
        "短縮よみ",
        "サジェストのみ",
        "固有名詞",
        "人名",
        "姓",
        "名",
        "組織",
        "地名",
        "名詞サ変",
        "名詞形動",
        "数",
        "アルファベット",
        "記号",
        "顔文字",
        "副詞",
        "連体詞",
        "接続詞",
        "感動詞",
        "接頭語",
        "助数詞",
        "接尾一般",
        "接尾人名",
        "接尾地名",
        "動詞ワ行五段",
        "動詞カ行五段",
        "動詞サ行五段",
        "動詞タ行五段",
        "動詞ナ行五段",
        "動詞マ行五段",
        "動詞ラ行五段",
        "動詞ガ行五段",
        "動詞バ行五段",
        "動詞ハ行四段",
        "動詞一段",
        "動詞カ変",
        "動詞サ変",
        "動詞ザ変",
        "動詞ラ変",
        "形容詞",
        "終助詞",
        "句読点",
        "独立語",
        "抑制単語",
    }
)

VALID_CANDIDATE_TYPES: tuple[str, ...] = ("hiragana", "katakana", "kanji")
VALID_OUTPUT_FORMATS: tuple[str, ...] = ("system", "user", "both")

DEFAULT_MIN_LENGTH: int = 3
DEFAULT_MAX_LENGTH: int = 12
DEFAULT_PROGRESS_INTERVAL: int = 100_000
