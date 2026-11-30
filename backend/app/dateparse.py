"""相对日期解析：用户说的"上个月""昨晚""上周五"由服务端确定性换算。

模型在小票上看得懂绝对日期，但对中文相对时间的换算会漂移，
所以把这段逻辑放在代码里，prompt 里只要求模型原样回填用户说法。
"""

from __future__ import annotations

import datetime as dt
import re

DAY = dt.timedelta(days=1)

CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
          "十一": 11, "十二": 12}

_TODAY_WORDS = ("今天", "今日", "今早", "今晚", "今晨")
_OTHER_DAY_WORDS = (
    "昨天", "昨晚", "前天", "大前天", "明天", "后天", "大后天",
    "上周", "下周", "本周", "上星期", "下星期", "本星期",
    "上月", "下月", "本月", "上个月", "下个月", "这个月",
    # 裸写的星期几也是“别的日期”：否则“周一……今天……”这种多日句
    # 会被 mentions_today_only 误判成只提今天，全强制回当天。
    "周一", "周二", "周三", "周四", "周五", "周六", "周日", "周天",
    "星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日", "星期天",
)
_EXPLICIT_DATE_RE = re.compile(
    r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}|(?<!\d)\d{1,2}月\d{1,2}[日号]"
    r"|(?:^|[，,、；;。\s和与及到至])\d{1,2}[./-]\d{1,2}(?![\d元折%.])"
)

# “11.7”“11-7”“11/7”这类不带年的月日写法（也可带“11.7号”）。
# 必须用分隔符定界，避免把金额小数误认成日期：前面须是开头、分隔符
# 或连接词（和/与/及/到/至，如“11.7和11.8”里的第二个日期），后面不能
# 是数字、元、折、% 或小数点——“62.6元”“3.5元”“花了12.5元”都不会
# 被认成日期，而句首的“11.7 高速费…”可以。
_MD_RE = re.compile(r"(?:^|[，,、；;。\s和与及到至])(\d{1,2})[./-](\d{1,2})(?![\d元折%.])")


def _month_day_noyear(text: str, today: dt.date) -> dt.date | None:
    """解析不带年的“月.日”写法；解析不出或日期不合法返回 None。"""
    if not text:
        return None
    for match in _MD_RE.finditer(text):
        try:
            return dt.date(today.year, int(match.group(1)), int(match.group(2)))
        except ValueError:
            continue
    return None


def mentions_today_only(text: str) -> bool:
    """整句话只提到今天、没提其它日子时返回 True。

    用户规则：提到今天就一定是当天。单日句子用它在服务端强制日期，
    不管模型在 occurred_at 里写了什么具体日期；多日句子
    （如“昨天……今天……”）不强制，沿用每笔自己的日期词。
    """
    if not text or not any(word in text for word in _TODAY_WORDS):
        return False
    if any(word in text for word in _OTHER_DAY_WORDS):
        return False
    return _EXPLICIT_DATE_RE.search(text) is None


def _weekday_index(word: str | None) -> int | None:
    """返回 0=周一 ... 6=周日。"""
    if not word:
        return None
    table = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
             "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6}
    return table.get(word)


# 星期几的字符：一二三四五六日天或数字 1-7。注意“一”后面跟“共”时
# 是“一共”（总共）不是周一——“上周一共花了多少钱”曾被误读成“上周一”，
# 整周只查了上周一那一天（2026-11-30 回归）。_WEEKDAY_CHAR 带捕获组，
# _WEEKDAY_CHAR_NC 不带，用在只做扫描匹配的地方。
_WEEKDAY_CHAR = r"((?:[二三四五六日天2-7]|一(?!共)|1))"
_WEEKDAY_CHAR_NC = r"(?:[二三四五六日天2-7]|一(?!共)|1)"


# 裸写的星期几：“周一”“星期二”前面没有上/下/这/本/每。
_BARE_WEEKDAY_RE = re.compile(r"(?<![上下这本每])(?:星期|周)" + _WEEKDAY_CHAR)


def _bare_weekday(text: str, today: dt.date) -> dt.date | None:
    """裸写的星期几指最近一次的那个星期几（今天就是则为今天）。

    回归 2026-11-18：用户说“周一晚上吃的饺子15元”“周二中午午饭10.9元”，
    模型按要求把时间词原样回填，但服务端只认带前缀的星期（上周一/这周一），
    裸“周一/周二”一路落空，默认记了当天 12:00。
    前面的上/这/本分支先处理带锚点的；下周/每周不在此列——“下周一”是
    未来，不能解析成过去的周一；“每周一”是循环，由备忘解析另行处理。
    """
    match = _BARE_WEEKDAY_RE.search(text or "")
    if not match:
        return None
    target = _weekday_index(match.group(1))
    if target is None:
        return None
    return today - ((today.weekday() - target) % 7) * DAY


def resolve_relative(text: str, today: dt.date) -> dt.date | None:
    """把一段自然语言里的相对日期表达解析成具体某天。解析不出返回 None。"""
    if not text:
        return None

    explicit = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", text)
    if explicit:
        try:
            return dt.date(int(explicit.group(1)), int(explicit.group(2)), int(explicit.group(3)))
        except ValueError:
            pass

    short = re.search(r"(?<!\d)(\d{1,2})月(\d{1,2})[日号]", text)
    if short:
        try:
            return dt.date(today.year, int(short.group(1)), int(short.group(2)))
        except ValueError:
            pass

    # 不带年的月日写法：“11.7 高速费…”——记账时模型常只把日期写在第一笔，
    # 其余笔靠整句话的上下文兜底继承，这一步认不出，整句的日期就丢了。
    month_day = _month_day_noyear(text, today)
    if month_day:
        return month_day

    if "大前天" in text:
        return today - 3 * DAY
    if "前天" in text:
        return today - 2 * DAY
    if "昨天" in text or "昨晚" in text:
        return today - DAY
    if "今天" in text or "今早" in text or "今晚" in text or "刚才" in text or "刚刚" in text:
        return today
    if "明天" in text:
        return today + DAY

    n_days = re.search(r"([0-9一二两三四五六七八九十]+)\s*天前", text)
    if n_days:
        raw = n_days.group(1)
        num = int(raw) if raw.isdigit() else CN_NUM.get(raw)
        if num:
            return today - num * DAY

    n_weeks = re.search(r"([0-9一二两三四五六七八九十]+)\s*(?:个)?(?:星期|周)前", text)
    if n_weeks:
        raw = n_weeks.group(1)
        num = int(raw) if raw.isdigit() else CN_NUM.get(raw)
        if num:
            return today - num * 7 * DAY

    last_weekday = re.search(r"上(?:个)?(?:星期|周)" + _WEEKDAY_CHAR, text)
    if last_weekday:
        target = _weekday_index(last_weekday.group(1))
        if target is not None:
            delta = (today.weekday() - target) % 7 or 7
            return today - delta * DAY

    this_weekday = re.search(r"(?:这|本)(?:个)?(?:星期|周)" + _WEEKDAY_CHAR, text)
    if this_weekday:
        target = _weekday_index(this_weekday.group(1))
        if target is not None:
            return today - ((today.weekday() - target) % 7) * DAY

    bare = _bare_weekday(text, today)
    if bare:
        return bare

    if "上上个月" in text:
        first = today.replace(day=1)
        prev = (first - DAY).replace(day=1)
        return (prev - DAY).replace(day=1)
    if "上个月" in text or "上月" in text:
        return (today.replace(day=1) - DAY).replace(day=1)
    if "这个月" in text or "本月" in text:
        return today.replace(day=1)

    if "去年" in text:
        return today.replace(year=today.year - 1)

    return None


def _single_day(text: str, today: dt.date) -> dt.date | None:
    """区间解析的第一步：识别"昨天""上周五""上个月3号"这类只指向某一天的说法。

    只认明确到"日"的表达；"上个月""今年"这类留给后面的区间逻辑，避免误判成整月第 1 天。
    """
    # 上个月3号 / 这个月15日 —— 先落到月初，再换成指定日
    month_day = re.search(r"(上上个月|上个?月|这个月|本月)\s*(\d{1,2})\s*[日号]", text)
    if month_day:
        month_start = resolve_relative(month_day.group(1), today)
        if month_start:
            try:
                return month_start.replace(day=int(month_day.group(2)))
            except ValueError:
                return None

    # 上周五 / 这周三：只有跟着数字或汉字星期的才算单日，"上个星期"仍走整周区间
    weekday = re.search(r"(上|这|本)(?:个)?(?:星期|周)" + _WEEKDAY_CHAR, text)
    if weekday:
        target = _weekday_index(weekday.group(2))
        if target is not None:
            offset = (today.weekday() - target) % 7
            if weekday.group(1) == "上":
                # 落在本周内就再退一周，保证"上周X"一定在过去
                return today - (offset + 7) * DAY
            return today - offset * DAY

    for word, delta in (("大前天", 3), ("前天", 2), ("昨天", 1), ("昨日", 1), ("昨晚", 1),
                        ("今天", 0), ("今日", 0), ("今晚", 0), ("刚才", 0), ("刚刚", 0)):
        if word in text:
            return today - delta * DAY

    # 裸写的星期几放“今天/昨天”这类明确相对日之后：句子同时提到今天和
    # 星期几时（“今天是周一”），今天优先；只有星期几时才按最近的算。
    bare = _bare_weekday(text, today)
    if bare:
        return bare

    n_days = re.search(r"([0-9一二两三四五六七八九十]+)\s*天前", text)
    if n_days:
        raw = n_days.group(1)
        num = int(raw) if raw.isdigit() else CN_NUM.get(raw)
        if num:
            return today - num * DAY

    explicit = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日号]?", text)
    if explicit:
        try:
            return dt.date(int(explicit.group(1)), int(explicit.group(2)), int(explicit.group(3)))
        except ValueError:
            pass

    month_only = re.search(r"(?<!\d)(\d{1,2})月(\d{1,2})[日号]", text)
    if month_only:
        try:
            return dt.date(today.year, int(month_only.group(1)), int(month_only.group(2)))
        except ValueError:
            pass

    month_day = _month_day_noyear(text, today)
    if month_day:
        return month_day

    return None


# 多日提及的扫描：按出现顺序找每一段单日说法，再由 _single_day 换算。
# 大前天必须排在前天前面，否则会被切成“大”+“前天”。
_DAY_MENTION_RE = re.compile(
    r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}[日号]?"
    r"|(?:上上个月|上个?月|这个月|本月)\s*\d{1,2}\s*[日号]"
    r"|(?<!\d)\d{1,2}月\d{1,2}[日号]"
    r"|(?:^|[，,、；;。\s和与及到至])\d{1,2}[./-]\d{1,2}(?![\d元折%.])"
    r"|(?:上|这|本)(?:个)?(?:星期|周)" + _WEEKDAY_CHAR_NC +
    r"|(?<![上下这本每])(?:星期|周)" + _WEEKDAY_CHAR_NC +
    r"|大前天|前天|昨天|昨日|昨晚|今天|今日|今晚|今早|明天|明早|明晚|后天"
    r"|[0-9一二两三四五六七八九十]+\s*天前"
)
# 两个单日说法之间只允许连接词/标点，才算“合起来查”；中间夹了别的
# 实义内容（例如“昨天记的账今天改一下”）不合并，避免把改账误读成查两天。
_CONNECTOR_GAPS = {"", "和", "与", "以及", "及", "到", "至", "加", "加上", "再加上", "并", "还有"}


def _is_connector_gap(gap: str) -> bool:
    cleaned = re.sub(r"[\s、，,。；;\-~+]", "", gap)
    return cleaned in _CONNECTOR_GAPS


def _multi_day_range(text: str, today: dt.date) -> tuple[dt.date | None, dt.date | None] | None:
    """“昨天和今天”“前天到今天”“昨天、今天”这类多日说法返回 [最早, 最晚]。

    只合并由连接词直接连起来的连续一段；单日说法、整周/整月区间不受影响。
    """
    mentions: list[tuple[int, int, dt.date]] = []
    for match in _DAY_MENTION_RE.finditer(text):
        day = _single_day(match.group(0), today)
        if day is not None:
            mentions.append((match.start(), match.end(), day))
    if len({day for _, _, day in mentions}) < 2:
        return None
    # 按连接词切段，取第一段含 2 个及以上不同日期的段。
    segment = [mentions[0][2]]
    for (prev_start, prev_end, _), (start, end, day) in zip(mentions, mentions[1:]):
        if _is_connector_gap(text[prev_end:start]):
            segment.append(day)
        else:
            if len(set(segment)) >= 2:
                return min(segment), max(segment)
            segment = [day]
    if len(set(segment)) >= 2:
        return min(segment), max(segment)
    return None


_WEEKDAY_OFFSET = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
                   "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6}
_RELATIVE_DAY_DELTA = {"今天": 0, "今日": 0, "今晚": 0, "明天": 1, "明早": 1, "明晚": 1,
                       "昨天": -1, "昨日": -1, "昨晚": -1, "前天": -2, "后天": 2}
# 一侧是星期几（可带这/本/上/下锚点，也可裸写“周五”），另一侧是星期几或
# 今天/昨天这类相对日。组 1-3 是左侧（锚点、星期、相对日），组 4-6 是右侧。
_DAY_SIDE_RE = (
    r"(?:(这|本|上|下)(?:个)?(?:星期|周)|(?:星期|周))?" + _WEEKDAY_CHAR +
    r"|(今天|今日|今晚|明天|明早|明晚|昨天|昨日|昨晚|前天|后天)"
)
_WEEKDAY_PAIR_RE = re.compile(
    rf"(?:{_DAY_SIDE_RE})\s*(?:到|至|-|~)\s*(?:{_DAY_SIDE_RE})"
)


def _weekday_range(text: str, today: dt.date) -> tuple[dt.date, dt.date] | None:
    """“这周一到周五”“周一到今天”这类星期组合范围。

    组合式解析，不是按词枚举：锚点（这/上/下周）定出周一，没锚点的一侧
    继承另一侧的锚点，都没有则用今天所在的周；相对日按今天换算。
    至少一侧是星期几，且整段须含“周/星期”二字，避免把“一到五”
    这类数量词误读成星期。起点晚于终点时终点顺延一周，保证范围非空。

    回归 2026-10-31：用户问“这周一到周五花了多少钱”，旧逻辑只认带
    前缀的星期（这周一），裸“周五”不是单日提及，“到周五”被丢掉，
    只算了周一一天，漏了周二到周五的 16 笔。
    """
    match = _WEEKDAY_PAIR_RE.search(text or "")
    if not match:
        return None
    whole = match.group(0)
    if "周" not in whole and "星期" not in whole:
        return None
    anchor1, week1, rel1, anchor2, week2, rel2 = match.groups()
    if not week1 and not week2:
        return None

    def monday_of(anchor: str | None) -> dt.date:
        monday = today - today.weekday() * DAY
        if anchor == "上":
            return monday - 7 * DAY
        if anchor == "下":
            return monday + 7 * DAY
        return monday

    base = monday_of(anchor1 or anchor2)

    def side_date(anchor_side: str | None, week_side: str | None, rel_side: str | None) -> dt.date:
        if week_side:
            day_base = monday_of(anchor_side) if anchor_side else base
            return day_base + _WEEKDAY_OFFSET[week_side] * DAY
        return today + _RELATIVE_DAY_DELTA[rel_side] * DAY

    start = side_date(anchor1, week1, rel1)
    end = side_date(anchor2, week2, rel2)
    if start > end:
        end += 7 * DAY
    return start, end


def _period_start(text: str, today: dt.date) -> dt.date | None:
    """整段时期的起点：上个月/本周/今年这类没有具体到日的说法。"""
    if "上上个月" in text:
        first = today.replace(day=1)
        prev = (first - DAY).replace(day=1)
        return (prev - DAY).replace(day=1)
    if "上个月" in text or "上月" in text:
        return (today.replace(day=1) - DAY).replace(day=1)
    if "这个月" in text or "本月" in text:
        return today.replace(day=1)
    monday = today - dt.timedelta(days=today.weekday())
    if "上周" in text or "上个星期" in text or "上星期" in text:
        return monday - 7 * DAY
    if "本周" in text or "这周" in text or "这个星期" in text or "本星期" in text:
        return monday
    if "今年" in text:
        return today.replace(month=1, day=1)
    if "去年" in text:
        return today.replace(year=today.year - 1, month=1, day=1)
    return None


def _to_now_range(text: str, today: dt.date) -> tuple[dt.date | None, dt.date | None] | None:
    """“从上周五到现在”“从上个月到现在”返回 [起点, 今天]。

    这类说法里“现在”是区间的终点，不是装饰词。旧逻辑先走 _single_day
    （上周五）或整月区间（上个月整月），把“到现在”丢掉，只查了起点那一天
    或起点那个月——这正是截图里两条查询的 bug。
    """
    if not re.search(r"(?:到现在|至今|到目前|以来)", text):
        return None
    start = _single_day(text, today) or _period_start(text, today)
    if start and start <= today:
        return start, today
    return None


def resolve_range(text: str, today: dt.date) -> tuple[dt.date | None, dt.date | None]:
    """把"上个月""今年""昨天""最近一周"等区间表达解析成 [start, end]，用于查询和报告。"""
    if not text:
        return None, None

    # 显式区间优先级最高：2026-10-01 到 10-07 之间不要被别的词抢走
    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日号]?\s*(?:到|至|-|~)\s*(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", text)
    if m:
        try:
            return (
                dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))),
                dt.date(int(m.group(4)), int(m.group(5)), int(m.group(6))),
            )
        except ValueError:
            pass

    # 跨年省略年份的写法：10月1日到10月7日
    m = re.search(r"(?<!\d)(\d{1,2})月(\d{1,2})[日号]?\s*(?:到|至|-|~)\s*(\d{1,2})月(\d{1,2})[日号]?", text)
    if m:
        try:
            return (
                dt.date(today.year, int(m.group(1)), int(m.group(2))),
                dt.date(today.year, int(m.group(3)), int(m.group(4))),
            )
        except ValueError:
            pass

    # 滚动窗口："最近7天""过去两个星期""近三个月"
    rolling = re.search(r"(?:最近|近|过去)\s*([0-9一二两三四五六七八九十]+)\s*(天|日|周|星期|个月|月)", text)
    if rolling:
        raw = rolling.group(1)
        num = int(raw) if raw.isdigit() else CN_NUM.get(raw)
        if num:
            unit = rolling.group(2)
            if unit in ("周", "星期"):
                num *= 7
            elif unit in ("个月", "月"):
                start = today.replace(day=1)
                for _ in range(num):
                    start = (start - DAY).replace(day=1)
                return start, today
            return today - (num - 1) * DAY, today

    # “从X到现在”必须早于单日/整月判断，否则起点那一天或那个月会把终点吃掉。
    to_now = _to_now_range(text, today)
    if to_now:
        return to_now

    # 星期组合范围（这周一到周五 / 周一到今天）必须早于单日判断，否则
    # _single_day 只取“周一”，把“到周五”丢掉，只算一天。
    weekday_range = _weekday_range(text, today)
    if weekday_range:
        return weekday_range

    # 多日说法（昨天和今天 / 前天到今天）必须早于单日判断，否则 _single_day
    # 只取第一个词（昨天），把“两天合计”误算成一天——这正是截图里的 bug。
    multi = _multi_day_range(text, today)
    if multi:
        return multi

    # 单日说法（昨天 / 上周五 / 上个月3号）必须早于整周、整月区间判断
    day = _single_day(text, today)
    if day:
        return day, day

    if "这个月" in text or "本月" in text:
        start = today.replace(day=1)
        nxt = (start + dt.timedelta(days=32)).replace(day=1)
        return start, min(today, nxt - DAY)
    if "上个月" in text or "上月" in text:
        start = (today.replace(day=1) - DAY).replace(day=1)
        return start, today.replace(day=1) - DAY

    monday = today - dt.timedelta(days=today.weekday())
    if "上周" in text or "上上个星期" in text or "上个星期" in text or "上星期" in text:
        return monday - 7 * DAY, monday - DAY
    if "本周" in text or "这周" in text or "这个星期" in text or "本星期" in text:
        return monday, today

    if "今年" in text:
        return today.replace(month=1, day=1), today
    if "去年" in text:
        start = today.replace(year=today.year - 1, month=1, day=1)
        return start, start.replace(month=12, day=31)
    if "最近一周" in text or "近一周" in text:
        return today - 6 * DAY, today
    if "最近一个月" in text or "近一个月" in text or "最近30天" in text:
        return today - 29 * DAY, today

    return None, None
