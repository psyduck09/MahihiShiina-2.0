"""Static definitions & math for the 60-Companion System (/pet).

Pure Python module (zero `disnake` dependencies) used by `EconomyDB`, `PveDB`,
economy/cultivation/pathway/combat hooks, and automated unit tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Any


def _cfg_val(cfg: dict[str, Any] | None, key: str, default: Any) -> Any:
    if not cfg:
        return default
    raw = cfg.get(key)
    return default if raw is None else raw


# ==============================================================================
# COMPANION SYSTEM — 57 COMPANIONS (20 Common, 15 Rare, 9 Epic, 8 Leg, 5 Mythic)
# ==============================================================================

PET_MAX_LEVEL = 50
PET_DEFAULT_MAX_SLOTS = 3

PET_TIER_META: dict[str, dict[str, Any]] = {
    "common": {"name": "Phổ Thông", "tag": "[Phổ Thông]", "order": 1, "default_rate": 58.9, "dupe_essence": 5, "upg_mult": 1.0, "color": 0x94A3B8},
    "rare": {"name": "Hiếm", "tag": "[Hiếm]", "order": 2, "default_rate": 30.0, "dupe_essence": 12, "upg_mult": 1.4, "color": 0x38BDF8},
    "epic": {"name": "Sử Thi", "tag": "[Sử Thi]", "order": 3, "default_rate": 10.0, "dupe_essence": 30, "upg_mult": 2.0, "color": 0xA855F7},
    "legendary": {"name": "Huyền Thoại", "tag": "[Huyền Thoại]", "order": 4, "default_rate": 1.0, "dupe_essence": 100, "upg_mult": 3.2, "color": 0xF59E0B},
    "mythic": {"name": "Thần Thoại", "tag": "[Thần Thoại]", "order": 5, "default_rate": 0.1, "dupe_essence": 350, "upg_mult": 5.0, "color": 0xEF4444},
}

PET_STAT_LABELS: dict[str, tuple[str, str]] = {
    # Farm stats: (label, suffix)
    "work_pct": ("Thưởng /work", "%"),
    "work_cd_pct": ("Giảm CD /work", "%"),
    "pet_exp_pct": ("EXP Companion", "%"),
    "exp_pct": ("Tu Vi", "%"),
    "linh_tran_pct": ("Linh Trần", "%"),
    "huyen_thiet_pct": ("Huyền Thiết", "%"),
    "linh_van_thach_pct": ("Linh Văn Thạch", "%"),
    # PvE combat stats
    "atk_pct": ("Công PvE", "%"),
    "hp_pct": ("Máu PvE", "%"),
    "def_pct": ("Thủ PvE", "%"),
    "spd": ("Tốc PvE", ""),
    "crit_pct": ("TLBK PvE", "%"),
    "cdmg_pct": ("STBK PvE", "%"),
}

FARM_STAT_KEYS: tuple[str, ...] = (
    "work_pct",
    "work_cd_pct",
    "pet_exp_pct",
    "exp_pct",
    "linh_tran_pct",
    "huyen_thiet_pct",
    "linh_van_thach_pct",
)

PVE_STAT_KEYS: tuple[str, ...] = (
    "atk_pct",
    "hp_pct",
    "def_pct",
    "spd",
    "crit_pct",
    "cdmg_pct",
)

PET_ARCHETYPE_LABELS: dict[str, str] = {
    "farm": "Hệ Farm & Tài Nguyên",
    "hybrid": "Hệ Đa Năng (Farm + PvE)",
    "pve": "Hệ Chiến Đấu PvE",
}

MYTHIC_SKILL_DESCRIPTIONS: dict[str, str] = {
    "crit_ramp": "Mỗi lần chí mạng trong trận tăng +2.5% TLBK và +5% STBK (tối đa 10 cộng dồn).",
    "tenth_roll_x5": "Khi đang trang bị: mỗi lượt quay Companion thứ 10, tỉ lệ ra Legendary và Mythic được x5.",
    "first_skill_guaranteed_crit": "Kỹ năng kích hoạt lần đầu tiên trong trận chắc chắn chí mạng và nhận thêm STBK = 2× TLBK.",
    "execute_below_5pct": "Gây sát thương khiến kẻ địch còn dưới 5% HP sẽ lập tức kết liễu (không áp dụng Hung Thú).",
    "revive_1hp": "Trong PvE, lần đầu chết trong trận sẽ hồi sinh với 1 HP (1 lần/trận).",
}

# Đường cong EXP từ Lv 1 -> Lv 49 (max Lv 50)
PET_EXP_PER_LEVEL: dict[int, int] = {
    lv: int(20 + 8 * (lv - 1) + 0.5 * (lv - 1) * (lv - 1))
    for lv in range(1, PET_MAX_LEVEL)
}

# Giữ tương thích ngược với code cũ nếu có import PET_STAR_BONUS
PET_STAR_BONUS: dict[int, float] = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0}


@dataclass(frozen=True)
class PetDef:
    id: str
    name: str
    tier: str       # "common" | "rare" | "epic" | "legendary" | "mythic"
    archetype: str  # "farm" | "hybrid" | "pve"
    stats: dict[str, float] = field(default_factory=dict)
    unique_skill: str | None = None
    lore: str = ""
    image_url: str = ""


# Ảnh minh họa Companion từ Google Drive (CDN direct link lh3.googleusercontent.com/d/<id>)
PET_DRIVE_IMAGE_IDS: dict[str, str] = {
    "acid": "1MJs3lQd4QVeRHh2npaSD7TVJu41JHDue",
    "aquila": "1LjK5ud13BimobqXRAqmNh9WpmlthQQdY",
    "axolotl": "1WfHIOVI2zIJPRSvFUB-iv8CjIeOYPmsZ",
    "bangboo": "19NnL-7bD4w9ikZiVyimnB90nCwvyu6R8",
    "baron_nashor": "16xFXi5LsFlYX2y6Yl0q4p3DLa-zj_fVV",
    "bazooka": "1rqM9jeEqxMbcwxlYfGNA2B1c2V_IFt_n",
    "bihyung": "1Z_IoVm2m0iFYrUuvDg2t1tRnLVe5_LLe",
    "catcake": "15Lqtim38YmMP7FcV8McCwCLqaHAoo6V0",
    "chan_lo": "1bwGRNGmSm1rklHIJ-1tx3inxL4KS8PAJ",
    "cuu_vi": "1gKOshQ0JF2cKbwTT2dgJYZft6MOpsThn",
    "dan_chu": "1v7ZF5Cdbmla6oFkuJYAiWznkAELo_L9u",
    "divine_skull_of_indulgence": "1iRcBDOAyUHUBPKm9fDOp8NpPO705hs8d",
    "eevee": "1E9hr_pBYSOzJShCVWoKzrHNynFkdyKIE",
    "garmentmaker": "1A5GZRKdIUhPvk1IVQNh1d8eBu5_0JXIY",
    "ghidorah": "1Wbe3FQsg4CIon6rUkkDhgfoBBzvgIccj",
    "gordo_slime": "1Jd0qYyA5Sal_4b2xcpdPsrL8P3HooDwY",
    "gromp": "1mJ5Fj8qOcd6C1dNZCW86ECXxk2r4rchM",
    "gun_devil": "1sOEqHhxofxdLj3z23xD3fo7tiZJ4ye3d",
    "hilichurl": "1IUKY_6fTPrF1iv1i5C99On4NGLgSSKY8",
    "indescribable_distance": "1x7tLioKLWpZiQNZx3eWhfb8Jo1ShKyRH",
    "irontomb": "18bggPjs5S_JdunO6btQxuVKCH1FIk8zK",
    "kaisel": "1768JT9l2Ar8JimVuHUYS-B59XnIVv_qn",
    "kakuja_dragon": "1w6Wuh3f3UoyUnYr1TyTSj-H_2xI6q5Lg",
    "kuuhenki": "1SLUZLbQMJdRPFz8Q7FAFyD_Jkviit-tu",
    "lunar_slime": "1hUSXcLuj9Oef-YGPKdabXYsMKjRWBIFm",
    "ma_tran_dieu_hanh_vinh_cuu": "1JCxEIbka4ksy517lXlZKjjfjRorY9FTk",
    "mem": "1huZlOof6YLd0uD6yNdAY-TnEtD2sPNie",
    "olaf": "1c2r4d6Q55W7o1CQAVK9DKEn8ae6XkEmT",
    "panda_jjk": "1FoRrx8MXA3hYJD_6N_fOAd-apewE4G0S",
    "pea_shooter": "1_ZgbaQat_atjoP5pHeS2M3GtyA47dfzW",
    "penguin_tft": "1YVI6k-eDAGS7EZUWnNsDBpUORZPMJFjO",
    "ran_doc": "14ACQ6s53Ao3qLlacTwVkjakzk-uXEWMD",
    "replica": "1kCp29CpVjAJaEZ2JsnRLpi3pJ-rB6cKH",
    "reze": "1GgJtPLgQeCfPgwITjlhYUKtgqwVwXpz4",
    "rift_herald": "1FeVqscRPo5HlqAkqHB6sfz1rM9tPkIyK",
    "robe": "1cwGZj_gwDW1rrKli73kpEjp-eqRhsF_o",
    "rong_trang_mat_xanh": "1t7W7fscMzvZfdXWssORTohnUvjviKH8F",
    "scuttle_crab": "1U0qSf_q9hMy4MAaMfHIt4wL1WBWgVkFj",
    "shenron": "1Q8jKyJ1s9wYh1utPfLD4wszN99Cm7-Rj",
    "super_shenron": "1jkGL8fUf7QjdEXFUTW_NqI4AcnPiJTrG",
    "sven": "1GCJXRwedgY4zPBTmMh6ciRpDrngDKOWk",
    "the_truth": "1nDizwSLQByWQ1GFUTzZzgc_d0ZfUYD23",
    "voidgrubs": "1qFGiZtEDdknJDK5mi7jHmofxIxVEz_9m",
    "warden": "1Ha373XM6tmhO1dHbuLtUFNeNXh9Lr0Ed",
    "wubbaboo": "1Kz4fcwtRWgFLPT2wtLOmiW23QDhoA2Fy",
    "yuumi": "1B5DhNnPd6ksqQl1PZxZ5eKvpCchQol5B",
}


def get_pet_image_url(pet_id: str | None) -> str:
    if not pet_id:
        return ""
    fid = PET_DRIVE_IMAGE_IDS.get(str(pet_id).strip().lower(), "")
    return f"https://lh3.googleusercontent.com/d/{fid}" if fid else ""


def _p(
    pid: str,
    name: str,
    tier: str,
    archetype: str,
    stats: dict[str, float],
    lore: str = "",
    unique_skill: str | None = None,
) -> PetDef:
    return PetDef(
        id=pid,
        name=name,
        tier=tier,
        archetype=archetype,
        stats=stats,
        unique_skill=unique_skill,
        lore=lore,
        image_url=get_pet_image_url(pid),
    )


PET_DEFS: dict[str, PetDef] = {p.id: p for p in (
    # ======================== COMMON (20 con — 1 dòng Farm) ========================
    _p("olaf", "Olaf", "common", "farm", {"work_pct": 3.0}, "Người tuyết chăm chỉ thích những cái ôm ấm áp."),
    _p("sven", "Sven", "common", "farm", {"work_cd_pct": 2.0}, "Chú tuần lộc chạy băng nhanh giúp rút ngắn thời gian nghỉ."),
    _p("hilichurl", "Hilichurl", "common", "farm", {"huyen_thiet_pct": 4.0}, "Cư dân Teyvat chăm chỉ nhặt nhạnh Huyền Thiết."),
    _p("bangboo", "Bangboo", "common", "farm", {"pet_exp_pct": 5.0}, "Trợ lý thông minh chuyên hỗ trợ huấn luyện Companion."),
    _p("ran_doc", "Rắn độc", "common", "farm", {"linh_tran_pct": 4.0}, "Lẩn khuất trong bụi rậm gom nhặt Linh Trần."),
    _p("penguin_tft", "Penguin tft", "common", "farm", {"work_pct": 3.0}, "Linh thú cày vàng miệt mài trên bàn cờ nhân phẩm."),
    _p("robe", "Robe", "common", "farm", {"exp_pct": 4.0}, "Chiếc áo choàng mang linh khí hỗ trợ tu luyện."),
    _p("cyrup", "Cyrup", "common", "farm", {"pet_exp_pct": 5.0}, "Bạn đồng hành nhiệt huyết giúp tăng tốc EXP Companion."),
    _p("pollux", "Pollux", "common", "farm", {"exp_pct": 4.0}, "Ánh sao song tử bồi đắp Tu Vi mỗi ngày."),
    _p("lunar_slime", "Lunar Slime", "common", "farm", {"linh_tran_pct": 4.0}, "Slime ánh trăng hấp thụ tinh hoa Linh Trần."),
    _p("wubbaboo", "Wubbaboo", "common", "farm", {"work_cd_pct": 2.0}, "Sinh vật năng lượng lơ lửng giúp hồi sức nhanh sau ca làm."),
    _p("thu_dai_dia", "Thú đại địa", "common", "farm", {"huyen_thiet_pct": 4.0}, "Đào bới lòng đất tìm kiếm mỏ Huyền Thiết."),
    _p("garmentmaker", "Garmentmaker", "common", "farm", {"work_pct": 3.0}, "Người thợ may cần mẫn tăng năng suất làm việc."),
    _p("gromp", "Gromp", "common", "farm", {"linh_tran_pct": 4.0}, "Cóc rừng Summoner's Rift rớt thêm Linh Trần."),
    _p("replica", "Replica", "common", "farm", {"linh_van_thach_pct": 3.0}, "Bản sao cơ khí hỗ trợ khắc Linh Văn Thạch."),
    _p("shenron", "Shenron", "common", "farm", {"exp_pct": 4.0}, "Rồng thần bản thường ban thêm Tu Vi cho người có duyên."),
    _p("eous", "Eous", "common", "farm", {"work_cd_pct": 2.0}, "Dẫn đường chuẩn xác giúp hoàn thành công việc nhanh hơn."),
    _p("seelie", "Seelie", "common", "farm", {"linh_van_thach_pct": 3.0}, "Tiên linh dẫn lối tới kho báu Linh Văn Thạch."),
    _p("axolotl", "Axolotl", "common", "farm", {"pet_exp_pct": 5.0}, "Kỳ nhông đáng yêu tiếp thêm động lực cho cả đội Companion."),
    _p("catcake", "Catcake", "common", "farm", {"work_pct": 3.0}, "Bánh mèo ngọt ngào giúp tăng thưởng /work."),

    # ======================== RARE (15 con — 2 Farm hoặc 1 Farm + 1 PvE) ========================
    _p("dan_chu", "Dân chủ", "rare", "farm", {"work_pct": 4.0, "work_cd_pct": 2.5}, "Tinh thần tự do dân chủ, làm việc hăng say không mệt mỏi."),
    _p("yuumi", "Yuumi", "rare", "farm", {"pet_exp_pct": 6.0, "exp_pct": 5.0}, "Cô mèo pháp sư bám vai chủ nhân buff cả Tu Vi lẫn EXP pet."),
    _p("little_ica", "Little Ica", "rare", "farm", {"exp_pct": 5.0, "linh_tran_pct": 5.0}, "Chú ngựa nhỏ dịu dàng thu gom linh khí và Linh Trần."),
    _p("eevee", "Eevee", "rare", "farm", {"pet_exp_pct": 6.0, "work_pct": 4.0}, "Linh thú tiến hóa đa dạng giúp farm cực kỳ hiệu quả."),
    _p("gordo_slime", "Gordo Slime", "rare", "farm", {"linh_tran_pct": 5.0, "huyen_thiet_pct": 5.0}, "Slime khổng lồ chứa đầy kho báu nguyên liệu PvE."),
    _p("pompom", "Pompom", "rare", "farm", {"work_pct": 4.0, "linh_van_thach_pct": 4.0}, "Trưởng tàu Astral Express chăm chỉ gom tiền và Linh Văn Thạch."),
    _p("kuuhenki", "Kuuhenki", "rare", "farm", {"exp_pct": 5.0, "linh_van_thach_pct": 4.0}, "Tinh linh cổ xưa dẫn dắt Tu Vi và Linh Văn."),
    _p("warden", "Warden", "rare", "hybrid", {"huyen_thiet_pct": 5.0, "hp_pct": 3.0}, "Kẻ gác đền vực sâu với sinh lực dồi dào."),
    _p("pea_shooter", "Pea shooter", "rare", "hybrid", {"work_pct": 4.0, "atk_pct": 2.5}, "Bắn đậu liên thanh giữ vườn và tăng nhẹ Công PvE."),
    _p("bazooka", "bazooka", "rare", "hybrid", {"huyen_thiet_pct": 5.0, "cdmg_pct": 4.0}, "Hỏa lực mạnh mẽ gia tăng Sát Thương Bạo Kích."),
    _p("panda_jjk", "Panda jjk", "rare", "hybrid", {"exp_pct": 5.0, "def_pct": 2.5}, "Chú hài ba lõi vững chắc giúp tăng Thủ PvE."),
    _p("aquila", "Aquila", "rare", "hybrid", {"work_cd_pct": 2.5, "spd": 1.5}, "Đôi cánh chim ưng tăng tốc độ ra đòn và rút ngắn CD."),
    _p("kaisel", "Kaisel", "rare", "hybrid", {"linh_tran_pct": 5.0, "spd": 1.5}, "Phi long bóng tối chao liệng với tốc độ vượt trội."),
    _p("voidgrubs", "Voidgrubs", "rare", "hybrid", {"linh_van_thach_pct": 4.0, "crit_pct": 1.5}, "Ấu trùng Hư Không hỗ trợ phá giáp và tăng TLBK."),
    _p("baron_nashor", "Baron Nashor", "rare", "hybrid", {"huyen_thiet_pct": 5.0, "atk_pct": 2.5}, "Quái vật hang Baron ban cường hóa Công PvE."),

    # ======================== EPIC (9 con — 2F+1PvE hoặc 1F+2PvE) ========================
    _p("bihyung", "Bihyung", "epic", "hybrid", {"work_pct": 5.0, "exp_pct": 7.0, "crit_pct": 2.0}, "Dokkaebi quản lý kênh Tinh Lưu, tài trợ Coin và Tu Vi."),
    _p("paimon", "Paimon", "epic", "hybrid", {"work_pct": 5.0, "pet_exp_pct": 8.0, "spd": 2.0}, "Lương thực khẩn cấp số một kiêm hướng dẫn viên mẫn cán."),
    _p("super_shenron", "Super Shenron", "epic", "hybrid", {"exp_pct": 7.0, "linh_van_thach_pct": 5.0, "hp_pct": 4.0}, "Siêu Rồng Thần vũ trụ ban phước sinh lực và Tu Vi."),
    _p("rong_trang_mat_xanh", "Rồng trắng mắt xanh", "epic", "hybrid", {"huyen_thiet_pct": 6.0, "atk_pct": 3.5, "cdmg_pct": 6.0}, "Huyền thoại hủy diệt với sát thương bạo kích áp đảo."),
    _p("ghidorah", "Ghidorah", "epic", "hybrid", {"linh_tran_pct": 6.0, "atk_pct": 3.5, "hp_pct": 4.0}, "Rồng ba đầu ngoài hành tinh công thủ toàn diện."),
    _p("reze", "Reze", "epic", "hybrid", {"work_cd_pct": 3.0, "crit_pct": 2.0, "cdmg_pct": 6.0}, "Bùng nổ chớp nhoáng với chỉ số bạo kích cực cao."),
    _p("gun_devil", "Gun Devil", "epic", "hybrid", {"huyen_thiet_pct": 6.0, "atk_pct": 3.5, "crit_pct": 2.0}, "Quỷ Súng mang hỏa lực áp chế mọi mục tiêu."),
    _p("ber", "Ber", "epic", "hybrid", {"linh_tran_pct": 6.0, "spd": 2.0, "atk_pct": 3.5}, "Kiến vương bóng tối tốc chiến tốc thắng."),
    _p("acnologia", "Acnologia", "epic", "hybrid", {"linh_van_thach_pct": 5.0, "atk_pct": 3.5, "def_pct": 3.5}, "Hắc Long Vương chế ngự cả tấn công lẫn phòng thủ."),

    # ======================== LEGENDARY (8 con — 1 Farm + 3 PvE) ========================
    _p("mem", "Mem", "legendary", "hybrid", {"pet_exp_pct": 10.0, "spd": 3.0, "crit_pct": 3.0, "hp_pct": 5.5}, "Sinh linh ký ức nâng đỡ đồng hành và đẩy nhịp trận đấu."),
    _p("irontomb", "Irontomb", "legendary", "hybrid", {"huyen_thiet_pct": 8.0, "def_pct": 5.0, "hp_pct": 5.5, "atk_pct": 5.0}, "Pháo đài sắt bất khả xâm phạm trên chiến trường."),
    _p("the_truth", "The Truth", "legendary", "hybrid", {"exp_pct": 10.0, "atk_pct": 5.0, "crit_pct": 3.0, "cdmg_pct": 8.0}, "Chân Lý tuyệt đối khuếch đại toàn diện sát thương chí mạng."),
    _p("chan_lo", "Chan lò", "legendary", "hybrid", {"work_pct": 7.0, "atk_pct": 5.0, "spd": 3.0, "cdmg_pct": 8.0}, "Tốc độ và bạo kích bùng nổ kèm năng suất cày tiền đỉnh cao."),
    _p("cuu_vi", "Cửu vĩ", "legendary", "hybrid", {"linh_tran_pct": 8.0, "atk_pct": 5.0, "hp_pct": 5.5, "crit_pct": 3.0}, "Hồ ly chín đuôi với nguồn chakra và sinh lực khổng lồ."),
    _p("kakuja_dragon", "Kakuja Dragon", "legendary", "hybrid", {"linh_van_thach_pct": 7.0, "atk_pct": 5.0, "def_pct": 5.0, "cdmg_pct": 8.0}, "Cự long Kakuja công thủ kiên cường, sát thương bạo kích sắc bén."),
    _p("rift_herald", "Rift Herald", "legendary", "hybrid", {"huyen_thiet_pct": 8.0, "hp_pct": 5.5, "def_pct": 5.0, "spd": 3.0}, "Sứ Giả Khe Nứt càn lướt bền bỉ trên mọi tầng tháp."),
    _p("scuttle_crab", "Scuttle Crab", "legendary", "hybrid", {"work_cd_pct": 4.0, "spd": 3.0, "def_pct": 5.0, "hp_pct": 5.5}, "Cua Kỳ Cục né tránh thần sầu, tăng tốc và chống chịu cực tốt."),

    # ======================== MYTHIC (5 con — 5 PvE + Unique Skill) ========================
    _p(
        "indescribable_distance",
        "Indescribable Distance",
        "mythic",
        "pve",
        {"atk_pct": 6.5, "crit_pct": 4.0, "cdmg_pct": 10.0, "spd": 4.0, "hp_pct": 7.0},
        "Cự ly bất khả miêu tả — càng đánh càng bạo kích điên cuồng.",
        unique_skill="crit_ramp",
    ),
    _p(
        "acid",
        "Acid",
        "mythic",
        "pve",
        {"atk_pct": 6.5, "def_pct": 6.5, "hp_pct": 7.0, "spd": 4.0, "crit_pct": 4.0},
        "Linh thú thần thoại khuếch đại vận may triệu hồi ở mỗi lượt thứ 10.",
        unique_skill="tenth_roll_x5",
    ),
    _p(
        "final_dragon_of_apocalypse",
        "Final Dragon of Apocalypse",
        "mythic",
        "pve",
        {"atk_pct": 11.5, "crit_pct": 4.0, "cdmg_pct": 10.0, "spd": 4.0},
        "Chung Cực Long Khải Huyền — đòn kỹ năng mở màn hủy diệt tuyệt đối.",
        unique_skill="first_skill_guaranteed_crit",
    ),
    _p(
        "divine_skull_of_indulgence",
        "Divine Skull of Indulgence",
        "mythic",
        "pve",
        {"atk_pct": 6.5, "crit_pct": 4.0, "cdmg_pct": 10.0, "def_pct": 6.5, "hp_pct": 7.0},
        "Thần Cốt Phóng Túng — kết liễu tức thì mọi kẻ địch dưới 5% HP.",
        unique_skill="execute_below_5pct",
    ),
    _p(
        "ma_tran_dieu_hanh_vinh_cuu",
        "Ma trận điều hành vĩnh cửu",
        "mythic",
        "pve",
        {"hp_pct": 7.0, "def_pct": 6.5, "spd": 4.0, "atk_pct": 6.5, "cdmg_pct": 10.0},
        "Cỗ máy vĩnh cửu đảo ngược cái chết lần đầu trong mỗi trận PvE.",
        unique_skill="revive_1hp",
    ),
)}

PET_ORDER: tuple[str, ...] = tuple(PET_DEFS.keys())

PETS_BY_TIER: dict[str, tuple[str, ...]] = {
    tier: tuple(pid for pid, p in PET_DEFS.items() if p.tier == tier)
    for tier in PET_TIER_META
}


def get_pet_def(pet_id: str | None) -> PetDef | None:
    if not pet_id:
        return None
    return PET_DEFS.get(str(pet_id).strip().lower())


def compute_pet_multiplier(
    level: int,
    stars: int = 1,
    *,
    story_boost_pct: int = 0,
    synergy_boost_pct: int = 0,
    effect_scale_pct: int = 100,
) -> float:
    """Lv.1 -> 1.00x; mỗi cấp +2%; tối đa Lv.50 -> đúng 2.00x chỉ số cơ bản."""
    lv = max(1, min(PET_MAX_LEVEL, int(level)))
    base_mult = 2.0 if lv >= PET_MAX_LEVEL else (1.0 + 0.02 * (lv - 1))
    if story_boost_pct > 0:
        base_mult *= 1.0 + max(0, int(story_boost_pct)) / 100.0
    if synergy_boost_pct > 0:
        base_mult *= 1.0 + max(0, int(synergy_boost_pct)) / 100.0
    scale = max(0.5, min(2.0, float(effect_scale_pct) / 100.0))
    return round(base_mult * scale, 4)


def compute_pet_effects(
    pet_id: str | None,
    level: int = 1,
    stars: int = 1,
    *,
    story_boost_pct: int = 0,
    synergy_boost_pct: int = 0,
    effect_scale_pct: int = 100,
) -> dict[str, Any]:
    """Tính chỉ số thực tế của 1 Companion ở cấp `level`."""
    pdef = get_pet_def(pet_id)
    out: dict[str, Any] = {k: 0.0 for k in (*FARM_STAT_KEYS, *PVE_STAT_KEYS)}
    # Giữ các key tương thích ngược với caller cũ
    out["daily_pct"] = 0
    out["shield_keep_chance"] = 0.0
    out["bank_cap_pct"] = 0
    out["rob_loss_reduce_pct"] = 0
    out["extra_digestion_chance"] = 0.0
    if pdef is None:
        return out

    mult = compute_pet_multiplier(
        level,
        stars,
        story_boost_pct=story_boost_pct,
        synergy_boost_pct=synergy_boost_pct,
        effect_scale_pct=effect_scale_pct,
    )
    for k, base_val in pdef.stats.items():
        if k in out:
            out[k] = round(float(base_val) * mult, 2)
    return out


def compute_companion_synergy_bonus(
    equipped_pet_ids: list[str],
    destiny_mods: dict[str, Any] | None = None,
) -> tuple[int, list[str]]:
    """Tính tổng % cộng hưởng từ các Nghịch Thiên Cải Mệnh Companion."""
    mods = destiny_mods or {}
    valid_defs = [PET_DEFS[pid] for pid in equipped_pet_ids if pid in PET_DEFS]
    n = len(valid_defs)
    if n == 0:
        return 0, []

    bonus_pct = 0
    active_names: list[str] = []

    # Cặp Đôi Hoàn Hảo: tối đa 2 slot, +50% (+75% nếu 2 con giống hệt nhau)
    if int(mods.get("pet_max_slots_override", 0) or 0) == 2 and n <= 2:
        if n == 2 and valid_defs[0].id == valid_defs[1].id:
            add = int(mods.get("pet_duo_same_bonus_pct", 75) or 75)
            bonus_pct += add
            active_names.append(f"Cặp Đôi Hoàn Hảo (+{add}%)")
        else:
            add = int(mods.get("pet_duo_bonus_pct", 50) or 50)
            bonus_pct += add
            active_names.append(f"Cặp Đôi Hoàn Hảo (+{add}%)")

    # Chung Tay Góp Sức: 3 pet khác tier -> +30%
    if int(mods.get("pet_synergy_diff_tiers_pct", 0) or 0) > 0 and n == 3:
        if len({d.tier for d in valid_defs}) == 3:
            add = int(mods["pet_synergy_diff_tiers_pct"])
            bonus_pct += add
            active_names.append(f"Chung Tay Góp Sức (+{add}%)")

    # Chiến Hữu Tốt Nhất: 3 pet giống hệt nhau -> +30%
    if int(mods.get("pet_synergy_same_trio_pct", 0) or 0) > 0 and n == 3:
        if len({d.id for d in valid_defs}) == 1:
            add = int(mods["pet_synergy_same_trio_pct"])
            bonus_pct += add
            active_names.append(f"Chiến Hữu Tốt Nhất (+{add}%)")

    return bonus_pct, active_names


def aggregate_equipped_companions(
    equipped_entries: list[dict[str, Any]],
    *,
    destiny_mods: dict[str, Any] | None = None,
    story_pet_stat_pct: int = 0,
    effect_scale_pct: int = 100,
) -> dict[str, Any]:
    """Tổng hợp chỉ số Farm, PvE và Unique Skill từ tối đa 3 Companion đang trang bị."""
    max_slots = 2 if int((destiny_mods or {}).get("pet_max_slots_override", 0) or 0) == 2 else PET_DEFAULT_MAX_SLOTS
    clipped = [e for e in equipped_entries if e.get("pet_id") in PET_DEFS][:max_slots]
    pet_ids = [str(e["pet_id"]) for e in clipped]
    synergy_pct, synergy_names = compute_companion_synergy_bonus(pet_ids, destiny_mods)

    totals: dict[str, float] = {k: 0.0 for k in (*FARM_STAT_KEYS, *PVE_STAT_KEYS)}
    active_skills: set[str] = set()
    equipped_details: list[dict[str, Any]] = []

    for entry in clipped:
        pid = str(entry["pet_id"])
        lv = max(1, min(PET_MAX_LEVEL, int(entry.get("level", 1))))
        pdef = PET_DEFS[pid]
        fx = compute_pet_effects(
            pid,
            lv,
            story_boost_pct=story_pet_stat_pct,
            synergy_boost_pct=synergy_pct,
            effect_scale_pct=effect_scale_pct,
        )
        for k in totals:
            totals[k] = round(totals[k] + float(fx.get(k, 0.0)), 2)
        if pdef.unique_skill:
            active_skills.add(pdef.unique_skill)
        equipped_details.append(
            {
                "pet_id": pid,
                "name": pdef.name,
                "tier": pdef.tier,
                "tier_tag": PET_TIER_META[pdef.tier]["tag"],
                "level": lv,
                "stars": int(entry.get("stars", 1)),
                "unique_skill": pdef.unique_skill,
                "image_url": pdef.image_url,
                "effects": fx,
            }
        )

    return {
        # Farm keys (giữ tương thích tên cũ + bổ sung tên mới)
        "pet_work_pct": round(totals["work_pct"], 2),
        "pet_work_cd_pct": round(totals["work_cd_pct"], 2),
        "pet_exp_pct": round(totals["pet_exp_pct"], 2),
        "exp_pct": round(totals["exp_pct"], 2),
        "linh_tran_pct": round(totals["linh_tran_pct"], 2),
        "huyen_thiet_pct": round(totals["huyen_thiet_pct"], 2),
        "linh_van_thach_pct": round(totals["linh_van_thach_pct"], 2),
        # PvE combat keys
        "atk_pct": round(totals["atk_pct"], 2),
        "hp_pct": round(totals["hp_pct"], 2),
        "def_pct": round(totals["def_pct"], 2),
        "spd": round(totals["spd"], 2),
        "crit_pct": round(totals["crit_pct"], 2),
        "cdmg_pct": round(totals["cdmg_pct"], 2),
        # Legacy compatibility keys (0 vì hệ mới chuyển sang Farm + PvE)
        "pet_daily_pct": 0,
        "shield_keep_chance": 0.0,
        "bank_cap_pct": 0,
        "rob_loss_reduce_pct": 0,
        "pet_digestion_chance": 0.0,
        # Metadata
        "max_slots": max_slots,
        "synergy_pct": synergy_pct,
        "synergy_names": synergy_names,
        "story_pet_stat_pct": int(story_pet_stat_pct),
        "active_skills": sorted(active_skills),
        "equipped_pets": equipped_details,
        "equipped_pet": equipped_details[0] if equipped_details else None,
    }


def format_pet_stats_summary(fx: dict[str, Any], *, compact: bool = False) -> str:
    """Hiển thị gọn các dòng chỉ số khác 0 của 1 Companion."""
    parts: list[str] = []
    for k in (*FARM_STAT_KEYS, *PVE_STAT_KEYS):
        val = float(fx.get(k, 0.0) or 0.0)
        if val <= 0.0:
            continue
        label, suffix = PET_STAT_LABELS[k]
        num_str = f"{val:g}"
        sign = "-" if k == "work_cd_pct" else "+"
        if compact:
            short = label.replace(" PvE", "").replace("Thưởng ", "")
            parts.append(f"`{sign}{num_str}{suffix}` {short}")
        else:
            parts.append(f"`{sign}{num_str}{suffix}` {label}")
    return ", ".join(parts) if parts else "*(Chưa có chỉ số)*"


def compute_pet_upgrade_cost(tier: str, current_level: int, *, essence_base: int = 10, coin_base: int = 800) -> tuple[int, int]:
    """Return (essence_cost, coin_cost) to upgrade from `current_level` -> `current_level + 1` (max Lv 50)."""
    t_mult = float(PET_TIER_META.get(tier, PET_TIER_META["common"])["upg_mult"])
    lv = max(1, min(PET_MAX_LEVEL - 1, int(current_level)))
    ess = max(1, int(round(essence_base * t_mult * (0.5 + 0.12 * lv))))
    coins = max(0, int(round(coin_base * t_mult * (0.4 + 0.15 * lv))))
    return ess, coins


def roll_single_pet_tier(
    *,
    pity_epic: int,
    pity_legendary: int,
    pity_mythic: int,
    cfg: dict[str, Any],
    min_rare: bool = False,
    rng: random.Random | None = None,
) -> str:
    r = rng or random
    cap_m = max(1, int(_cfg_val(cfg, "pity_mythic", 400)))
    cap_l = max(1, int(_cfg_val(cfg, "pity_legendary", 80)))
    cap_e = max(1, int(_cfg_val(cfg, "pity_epic", 15)))

    if pity_mythic + 1 >= cap_m:
        return "mythic"
    if pity_legendary + 1 >= cap_l:
        return "legendary"
    if pity_epic + 1 >= cap_e:
        tiers = ("mythic", "legendary", "epic")
    elif min_rare:
        tiers = ("mythic", "legendary", "epic", "rare")
    else:
        tiers = ("mythic", "legendary", "epic", "rare", "common")

    weights = {
        "common": max(0.0, float(_cfg_val(cfg, "rate_common", 58.9))),
        "rare": max(0.0, float(_cfg_val(cfg, "rate_rare", 30.0))),
        "epic": max(0.0, float(_cfg_val(cfg, "rate_epic", 10.0))),
        "legendary": max(0.0, float(_cfg_val(cfg, "rate_legendary", 1.0))),
        "mythic": max(0.0, float(_cfg_val(cfg, "rate_mythic", 0.1))),
    }
    pool = [(t, weights[t]) for t in tiers if weights[t] > 0.0]
    total_w = sum(w for _, w in pool)
    if total_w <= 0.0:
        return tiers[-1]

    pick = r.random() * total_w
    acc = 0.0
    for t, w in pool:
        acc += w
        if pick < acc:
            return t
    return pool[-1][0]
