"""Companion Pet Gacha & Progression slash commands (/pet roll|bag|equip|upgrade|codex|config)."""

from __future__ import annotations

import asyncio
import math
from typing import Any

import disnake
from disnake.ext import commands

import config
from cogs.Economy.stories import announce_story_unlocks
from utils.audit_logger import emit_log
from utils.economy_db import (
    EconomyError,
    InsufficientFundsError,
    fmt_coins,
    get_economy_db,
)
from utils.story_pet_data import (
    MYTHIC_SKILL_DESCRIPTIONS,
    PET_ARCHETYPE_LABELS,
    PET_DEFS,
    PET_MAX_LEVEL,
    PET_ORDER,
    PET_TIER_META,
    compute_pet_effects,
    compute_pet_upgrade_cost,
    format_pet_stats_summary,
    get_pet_image_url,
)
from utils.ui import (
    EmbedPaginatorView,
    Theme,
    chunk_items,
    disable_all_buttons,
    info_embed,
    make_embed,
    send_error,
    success_embed,
    warning_embed,
)

PET_CONFIG_KEYS: dict[str, str] = {
    "roll_1_cost": "PET_CONFIG.roll_1_cost",
    "roll_10_cost": "PET_CONFIG.roll_10_cost",
    "rate_common": "PET_CONFIG.rate_common",
    "rate_rare": "PET_CONFIG.rate_rare",
    "rate_epic": "PET_CONFIG.rate_epic",
    "rate_legendary": "PET_CONFIG.rate_legendary",
    "rate_mythic": "PET_CONFIG.rate_mythic",
    "pity_epic": "PET_CONFIG.pity_epic",
    "pity_legendary": "PET_CONFIG.pity_legendary",
    "pity_mythic": "PET_CONFIG.pity_mythic",
    "upgrade_essence_base": "PET_CONFIG.upgrade_essence_base",
    "upgrade_coin_base": "PET_CONFIG.upgrade_coin_base",
    "exp_daily": "PET_CONFIG.exp_daily",
    "exp_work": "PET_CONFIG.exp_work",
    "effect_scale_pct": "PET_CONFIG.effect_scale_pct",
}

PET_CONFIG_EDIT_CHOICES: list[str] = [k for k in PET_CONFIG_KEYS if k != "rate_common"]


def _cfg_val(cfg: dict[str, Any] | None, key: str, default: Any) -> Any:
    if not cfg:
        return default
    raw = cfg.get(key)
    return default if raw is None else raw


def format_pet_effect_line(archetype: str, fx: dict[str, Any], *, compact: bool = False) -> str:
    return format_pet_stats_summary(fx, compact=compact)


class PetRollAgainView(disnake.ui.View):
    """Quick replay buttons after opening 1 or 10 Pet Contracts (double-click protected + timeout cleanup)."""

    def __init__(self, cog: "PetCommands", user_id: int):
        super().__init__(timeout=60.0)
        self.cog = cog
        self.user_id = user_id
        self._busy = False
        self.message: disnake.Message | None = None
        pet_cfg = config.get_setting("PET_CONFIG", {}) or {}
        c1 = int(_cfg_val(pet_cfg, "roll_1_cost", 1500))
        c10 = int(_cfg_val(pet_cfg, "roll_10_cost", 13500))
        self.roll1_btn.label = f"Quay tiếp x1 ({fmt_coins(c1)})"
        self.roll10_btn.label = f"Quay tiếp x10 ({fmt_coins(c10)})"

    async def interaction_check(self, interaction: disnake.MessageInteraction) -> bool:
        if interaction.author.id != self.user_id:
            await interaction.response.send_message("Hãy tự dùng `/pet roll` để mở Khế Ước của bạn.", ephemeral=True)
            return False
        return True

    async def _handle_roll(self, interaction: disnake.MessageInteraction, count: int) -> None:
        if self._busy:
            await interaction.response.send_message(
                "Đang xử lý lượt triệu hồi trước, vui lòng chờ hoàn tất.",
                ephemeral=True,
            )
            return
        self._busy = True
        try:
            await interaction.response.defer()
            await self.cog._execute_roll(interaction, count, edit_existing=True, deferred=True, parent_view=self)
        finally:
            self._busy = False

    @disnake.ui.button(label="Quay tiếp x1", style=disnake.ButtonStyle.primary)
    async def roll1_btn(self, button: disnake.ui.Button, interaction: disnake.MessageInteraction):
        await self._handle_roll(interaction, 1)

    @disnake.ui.button(label="Quay tiếp x10", style=disnake.ButtonStyle.success)
    async def roll10_btn(self, button: disnake.ui.Button, interaction: disnake.MessageInteraction):
        await self._handle_roll(interaction, 10)

    async def on_timeout(self) -> None:
        disable_all_buttons(self)
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (disnake.Forbidden, disnake.HTTPException):
                pass


class PetCommands(commands.Cog):
    """Companion Pet Gacha, Star-Merge & Level-Up system (/pet)."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = get_economy_db()
        self._active_rolls: set[tuple[int, int]] = set()

    async def _ensure_enabled(self, inter: disnake.ApplicationCommandInteraction | disnake.MessageInteraction) -> bool:
        if inter.guild is None:
            if isinstance(inter, disnake.ApplicationCommandInteraction):
                await send_error(inter, "Lệnh này chỉ sử dụng trong server.")
            return False
        if not config.is_feature_enabled("economy", True):
            if isinstance(inter, disnake.ApplicationCommandInteraction):
                await send_error(inter, "Hệ thống Economy hiện đang tắt trên server này.")
            return False
        if not config.is_feature_enabled("pets", True):
            if isinstance(inter, disnake.ApplicationCommandInteraction):
                await send_error(inter, "Hệ thống Linh Thú (`/pet`) hiện đang tạm tắt trong cấu hình server.")
            return False
        ch_err = config.check_economy_channel_access(getattr(inter, "channel", None))
        if ch_err:
            if isinstance(inter, disnake.ApplicationCommandInteraction):
                await send_error(inter, ch_err, title="Kênh bị giới hạn lệnh Economy")
            return False
        return True

    async def _autocomplete_owned_pets(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user_input: str,
    ) -> dict[str, str]:
        q = (user_input or "").strip().lower()
        choices: dict[str, str] = {"Cho Linh Thú nghỉ ngơi (clear)": "clear"}
        if inter.guild is None:
            return choices
        bag = await asyncio.to_thread(self.db.get_pet_bag, inter.guild.id, inter.author.id)
        for p in bag["pets"]:
            label = f"{p['tier_tag']} {p['name']} (Lv.{p['level']} • {'★' * p['stars']})"[:95]
            if not q or q in label.lower() or q in p["pet_id"]:
                choices[label] = p["pet_id"]
        return dict(list(choices.items())[:25])

    async def _autocomplete_upgradable_pets(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user_input: str,
    ) -> dict[str, str]:
        q = (user_input or "").strip().lower()
        if inter.guild is None:
            return {}
        pet_cfg = config.get_setting("PET_CONFIG", {}) or {}
        ess_base = max(1, int(_cfg_val(pet_cfg, "upgrade_essence_base", 10)))
        coin_base = max(0, int(_cfg_val(pet_cfg, "upgrade_coin_base", 800)))
        bag = await asyncio.to_thread(self.db.get_pet_bag, inter.guild.id, inter.author.id)
        choices: dict[str, str] = {}
        for p in bag["pets"]:
            if int(p["level"]) >= PET_MAX_LEVEL:
                continue
            ess_c, coin_c = compute_pet_upgrade_cost(
                p["tier"], p["level"], essence_base=ess_base, coin_base=coin_base
            )
            label = f"{p['tier_tag']} {p['name']} (Lv.{p['level']}->Lv.{p['level'] + 1}: {ess_c} Tinh Hoa + {coin_c:,} SC)"[:95]
            if not q or q in label.lower() or q in p["pet_id"]:
                choices[label] = p["pet_id"]
        return dict(list(choices.items())[:25])

    @staticmethod
    def _build_bag_embeds(target: disnake.abc.User, requester: disnake.abc.User, bag: dict[str, Any]) -> list[disnake.Embed]:
        pet_cfg = config.get_setting("PET_CONFIG", {}) or {}
        cap_e = int(_cfg_val(pet_cfg, "pity_epic", 15))
        cap_l = int(_cfg_val(pet_cfg, "pity_legendary", 80))
        cap_m = int(_cfg_val(pet_cfg, "pity_mythic", 400))

        eq_list = bag.get("equipped_pets") or []
        max_slots = int(bag.get("max_slots", 3))
        bonuses = bag.get("bonuses") or {}
        if eq_list:
            slot_lines: list[str] = []
            for s_idx, eq_item in enumerate(eq_list, start=1):
                sk_txt = ""
                if eq_item.get("unique_skill"):
                    sk_txt = f" • *{MYTHIC_SKILL_DESCRIPTIONS.get(eq_item['unique_skill'], '')}*"
                slot_lines.append(
                    f"`Slot {s_idx}` {eq_item['tier_tag']} **{eq_item['name']}** (**Lv.{eq_item['level']}**) — "
                    f"{format_pet_stats_summary(eq_item['effects'], compact=True)}{sk_txt}"
                )
            syn_names = bonuses.get("synergy_names") or []
            if syn_names:
                slot_lines.append(f"**Cộng hưởng:** {', '.join(syn_names)}")
            if int(bag.get("story_boost_pct", 0) or 0) > 0:
                slot_lines.append(f"**Muôn Thú Hiệu Triệu:** `+{bag['story_boost_pct']}%` chỉ số Companion")
            eq_value = "\n".join(slot_lines)[:1024]
        else:
            eq_value = "*(Chưa trang bị — dùng `/pet roll` hoặc `/pet equip`)*"

        pages = chunk_items(bag["pets"], 6) if bag["pets"] else [[]]
        primary_img = get_pet_image_url(eq_list[0]["pet_id"]) if eq_list else ""
        thumb_url = primary_img or target.display_avatar.url
        embeds: list[disnake.Embed] = []
        total_pages = len(pages)
        for page_idx, chunk in enumerate(pages, start=1):
            embed = make_embed(
                title=f"Khế Ước Companion — {target.display_name}",
                description=(
                    f"Bộ sưu tập: **`{bag['owned_count']}/{bag['total_species']}`** loài • "
                    f"Slot trang bị: **`{len(eq_list)}/{max_slots}`** • "
                    f"Tổng lượt quay: **`{bag['total_rolls']:,}`**\n"
                    f"Tinh Hoa Linh Thú: **`{bag['essence']:,}`**\n"
                    f"Bảo hiểm: Tím **`{bag['pity_epic']}/{cap_e}`** • "
                    f"Cam **`{bag['pity_legendary']}/{cap_l}`** • "
                    f"Đỏ **`{bag['pity_mythic']}/{cap_m}`**"
                ),
                color=Theme.PRIMARY,
                author=target,
                thumbnail=thumb_url,
                requester=requester,
                footer=f"Trang {page_idx}/{total_pages} • Sở hữu {bag['owned_count']}/{bag['total_species']} loài",
            )
            embed.add_field(name=f"Companion Đang Đồng Hành ({len(eq_list)}/{max_slots})", value=eq_value, inline=False)
            if chunk:
                list_lines = []
                for p in chunk:
                    eq_tag = f" `[Đang dùng x{p.get('equipped_copies', 1)}]`" if p["equipped"] else ""
                    list_lines.append(
                        f"- {p['tier_tag']} **{p['name']}** (`Lv.{p['level']}` • `x{p.get('count', 1)}`){eq_tag} — "
                        f"{format_pet_stats_summary(p['effects'], compact=True)}"
                    )
                embed.add_field(
                    name=f"Danh Sách Companion ({(page_idx - 1) * 6 + 1}–{(page_idx - 1) * 6 + len(chunk)}/{bag['owned_count']})",
                    value="\n".join(list_lines)[:1024],
                    inline=False,
                )
            else:
                embed.add_field(
                    name="Danh Sách Companion",
                    value="*Túi trống — dùng `/pet roll` để triệu hồi Companion đầu tiên!*",
                    inline=False,
                )
            embeds.append(embed)
        return embeds

    async def _send_roll_error(
        self,
        inter: disnake.ApplicationCommandInteraction | disnake.MessageInteraction,
        title: str,
        msg: str,
        *,
        edit_existing: bool,
        deferred: bool,
    ) -> None:
        if deferred:
            await inter.followup.send(embed=warning_embed(title, msg), ephemeral=True)
        elif edit_existing:
            await inter.response.send_message(embed=warning_embed(title, msg), ephemeral=True)
        else:
            await send_error(inter, msg, title=title)

    async def _execute_roll(
        self,
        inter: disnake.ApplicationCommandInteraction | disnake.MessageInteraction,
        count: int,
        *,
        edit_existing: bool = False,
        deferred: bool = False,
        parent_view: PetRollAgainView | None = None,
    ) -> None:
        if not await self._ensure_enabled(inter):
            if edit_existing:
                await self._send_roll_error(
                    inter,
                    "Không khả dụng",
                    "Tính năng Linh Thú hiện không khả dụng ở kênh này.",
                    edit_existing=edit_existing,
                    deferred=deferred,
                )
            return

        roll_key = (inter.guild.id, inter.author.id)
        if roll_key in self._active_rolls:
            await self._send_roll_error(
                inter,
                "Đang xử lý lượt triệu hồi",
                "Bạn đang có một lượt mở Khế Ước đang chạy. Vui lòng chờ hoàn tất.",
                edit_existing=edit_existing,
                deferred=deferred,
            )
            return

        self._active_rolls.add(roll_key)
        try:
            res = await asyncio.to_thread(self.db.roll_pets, inter.guild.id, inter.author.id, count)
        except InsufficientFundsError as exc:
            msg = f"Cần **{fmt_coins(exc.required)}** trong ví tiền mặt để mở Khế Ước (hiện có **{fmt_coins(exc.balance)}**)."
            await self._send_roll_error(inter, "Không đủ tiền mặt", msg, edit_existing=edit_existing, deferred=deferred)
            return
        except EconomyError as exc:
            await self._send_roll_error(inter, "Không thể mở Khế Ước", str(exc), edit_existing=edit_existing, deferred=deferred)
            return
        finally:
            self._active_rolls.discard(roll_key)

        pet_cfg = config.get_setting("PET_CONFIG", {}) or {}
        cap_e = int(_cfg_val(pet_cfg, "pity_epic", 15))
        cap_l = int(_cfg_val(pet_cfg, "pity_legendary", 80))
        cap_m = int(_cfg_val(pet_cfg, "pity_mythic", 400))
        rate_l = float(_cfg_val(pet_cfg, "rate_legendary", 1.0))
        rate_m = float(_cfg_val(pet_cfg, "rate_mythic", 0.1))

        best_order = 1
        best_img = ""
        best_img_order = 0
        lines: list[str] = []
        for idx, item in enumerate(res["results"], start=1):
            t_order = PET_TIER_META[item["tier"]]["order"]
            best_order = max(best_order, t_order)
            img = get_pet_image_url(item["pet_id"])
            if img and t_order >= best_img_order:
                best_img = img
                best_img_order = t_order
            if item["status"] == "new":
                st_txt = "**[MỚI — x1]**"
            else:
                st_txt = f"*[Trùng x{item.get('count_after', 2)} -> +{item['essence_gained']} Tinh Hoa]*"
            prefix = f"`{idx:02d}.` " if count > 1 else "- "
            lines.append(f"{prefix}{item['tier_tag']} **{item['name']}** — {st_txt}")

        best_tier_key = next((k for k, v in PET_TIER_META.items() if v["order"] == best_order), "common")
        color = PET_TIER_META[best_tier_key]["color"]

        embed = make_embed(
            title=f"Triệu Hồi Khế Ước Linh Thú (x{count})",
            description=(
                f"Chi phí: **`-{fmt_coins(res['cost'])}`** • Ví còn lại: **{fmt_coins(res['balance_after'])}**\n"
                f"Tinh Hoa hiện có: **`{res['essence_after']:,}`** "
                + (f"*(+{res['essence_gained']:,} từ trùng 5★)*" if res["essence_gained"] > 0 else "")
                + "\n\n"
                + "\n".join(lines)
            ),
            color=color,
            author=inter.author,
            image=best_img or None,
            footer=(
                f"Bảo hiểm Tím: {res['pity_epic']}/{cap_e} • "
                f"Cam ({rate_l:g}%): {res['pity_legendary']}/{cap_l} • "
                f"Đỏ ({rate_m:g}%): {res['pity_mythic']}/{cap_m} • "
                f"Bộ sưu tập: {res['species_owned']}/{len(PET_DEFS)}"
            ),
            requester=inter.author,
        )
        view = PetRollAgainView(self, inter.author.id)
        if parent_view is not None:
            parent_view.stop()
        if deferred:
            await inter.edit_original_response(embed=embed, view=view)
            view.message = getattr(inter, "message", None)
        elif edit_existing:
            await inter.response.edit_message(embed=embed, view=view)
            view.message = getattr(inter, "message", None)
        else:
            await inter.response.send_message(embed=embed, view=view)
            try:
                view.message = await inter.original_message()
            except Exception:
                view.message = None

        story_unlocks = res.get("story_unlocks") or []
        if story_unlocks and config.is_feature_enabled("stories", True):
            await announce_story_unlocks(
                self.bot,
                inter.channel,
                inter.guild.id,
                inter.author,
                story_unlocks,
                source="pet_roll",
            )

    @commands.slash_command(name="pet", description="Hệ thống Linh Thú Đồng Hành — Triệu hồi Khế Ước, tăng sao và nâng cấp")
    async def pet_group(self, inter: disnake.ApplicationCommandInteraction):
        pass

    @pet_group.sub_command(name="roll", description="Mở 1 hoặc 10 Khế Ước Linh Thú (x10 cam kết tối thiểu bậc Hiếm+)")
    async def pet_roll(
        self,
        inter: disnake.ApplicationCommandInteraction,
        count: int = commands.Param(
            default=1,
            choices={"Quay 1 Khế Ước": 1, "Quay 10 Khế Ước (Cam kết Hiếm+)": 10},
            description="Số lượng Khế Ước muốn mở",
        ),
    ):
        await self._execute_roll(inter, int(count), edit_existing=False)

    @pet_group.sub_command(name="bag", description="Xem túi Linh Thú, cấp độ, số sao, Tinh Hoa và tiến độ bảo hiểm Gacha")
    async def pet_bag(
        self,
        inter: disnake.ApplicationCommandInteraction,
        member: disnake.Member = commands.Param(default=None, description="Thành viên muốn xem (bỏ trống = chính bạn)"),
    ):
        if not await self._ensure_enabled(inter):
            return
        target = member or inter.author
        if target.bot:
            await send_error(inter, "Bot không nuôi Linh Thú.")
            return

        bag = await asyncio.to_thread(self.db.get_pet_bag, inter.guild.id, target.id)
        embeds = self._build_bag_embeds(target, inter.author, bag)
        if len(embeds) == 1:
            await inter.response.send_message(embed=embeds[0])
        else:
            await inter.response.send_message(embed=embeds[0], view=EmbedPaginatorView(embeds, author_id=inter.author.id))

    @pet_group.sub_command(name="equip", description="Trang bị Companion vào 1 trong 3 slot (tối đa 3 con, hỗ trợ mặc trùng nếu có >= 2 bản sao)")
    async def pet_equip(
        self,
        inter: disnake.ApplicationCommandInteraction,
        pet_id: str = commands.Param(
            autocomplete=_autocomplete_owned_pets,
            description="Chọn Companion muốn đồng hành (hoặc 'clear' để tháo)",
        ),
        slot: int = commands.Param(
            default=None,
            ge=1,
            le=3,
            description="Vị trí slot (1, 2 hoặc 3; bỏ trống = tự điền slot trống)",
        ),
    ):
        if not await self._ensure_enabled(inter):
            return
        try:
            bag = await asyncio.to_thread(self.db.equip_pet, inter.guild.id, inter.author.id, pet_id, slot=slot)
        except EconomyError as exc:
            await send_error(inter, str(exc))
            return

        eq_list = bag.get("equipped_pets") or []
        if not eq_list:
            await inter.response.send_message(
                embed=info_embed("Đã Cho Companion Nghỉ Ngơi", "Hiện không có Companion nào đang đồng hành.", requester=inter.author)
            )
            return

        lines = [
            f"`Slot {i}` {p['tier_tag']} **{p['name']}** (**Lv.{p['level']}**) — {format_pet_stats_summary(p['effects'], compact=True)}"
            for i, p in enumerate(eq_list, start=1)
        ]
        embed = success_embed(
            f"Đội Hình Companion ({len(eq_list)}/{bag.get('max_slots', 3)} Slot)",
            "\n".join(lines),
            requester=inter.author,
        )
        eq_img = get_pet_image_url(pet_id) or get_pet_image_url(eq_list[0]["pet_id"])
        if eq_img:
            embed.set_image(url=eq_img)
        await inter.response.send_message(embed=embed)

    @pet_group.sub_command(name="upgrade", description="Dùng Tinh Hoa và Coin để nâng cấp nhanh cho Companion (tối đa Lv.50)")
    async def pet_upgrade(
        self,
        inter: disnake.ApplicationCommandInteraction,
        pet_id: str = commands.Param(
            autocomplete=_autocomplete_upgradable_pets,
            description="Chọn Companion muốn nâng cấp",
        ),
    ):
        if not await self._ensure_enabled(inter):
            return
        try:
            res = await asyncio.to_thread(self.db.upgrade_pet_with_essence, inter.guild.id, inter.author.id, pet_id)
        except InsufficientFundsError as exc:
            await send_error(inter, str(exc))
            return
        except EconomyError as exc:
            await send_error(inter, str(exc))
            return

        p = res["pet"]
        embed = success_embed(
            "Nâng Cấp Companion Thành Công",
            (
                f"{p['tier_tag']} **{p['name']}** đã lên cấp **Lv.{res['old_level']} -> Lv.{res['new_level']}**!\n\n"
                f"- **Tiêu hao:** `-{res['essence_spent']:,}` Tinh Hoa & `-{fmt_coins(res['coin_spent'])}`\n"
                f"- **Còn lại:** `{res['essence_after']:,}` Tinh Hoa • Ví: **{fmt_coins(res['balance_after'])}**\n"
                f"- **Hiệu lực mới (`x{p['multiplier']:.2f}`):** {format_pet_stats_summary(p['effects'])}"
            ),
            requester=inter.author,
        )
        upg_img = get_pet_image_url(p["pet_id"])
        if upg_img:
            embed.set_thumbnail(url=upg_img)
        await inter.response.send_message(embed=embed)

    async def _autocomplete_all_pets(
        self,
        inter: disnake.ApplicationCommandInteraction,
        user_input: str,
    ) -> dict[str, str]:
        q = (user_input or "").strip().lower()
        choices: dict[str, str] = {}
        for pid in PET_ORDER:
            pdef = PET_DEFS[pid]
            t_tag = PET_TIER_META[pdef.tier]["tag"]
            label = f"{t_tag} {pdef.name}"[:95]
            if not q or q in label.lower() or q in pid:
                choices[label] = pid
        return dict(list(choices.items())[:25])

    @pet_group.sub_command(name="codex", description="Xem sổ tay 57 Companion, ảnh minh họa và bảng tỉ lệ triệu hồi hiện hành")
    async def pet_codex(
        self,
        inter: disnake.ApplicationCommandInteraction,
        tier: str = commands.Param(
            default="all",
            choices={
                "Tất cả 5 bậc (57 loài)": "all",
                "[Phổ Thông - 20]": "common",
                "[Hiếm - 15]": "rare",
                "[Sử Thi - 9]": "epic",
                "[Huyền Thoại - 8]": "legendary",
                "[Thần Thoại - 5]": "mythic",
            },
            description="Lọc theo bậc hiếm",
        ),
        pet: str = commands.Param(
            default=None,
            autocomplete=_autocomplete_all_pets,
            description="Xem chi tiết & ảnh minh họa 1 Companion cụ thể",
        ),
    ):
        if not await self._ensure_enabled(inter):
            return
        pet_cfg = config.get_setting("PET_CONFIG", {}) or {}
        rates = {
            "common": float(_cfg_val(pet_cfg, "rate_common", 58.9)),
            "rare": float(_cfg_val(pet_cfg, "rate_rare", 30.0)),
            "epic": float(_cfg_val(pet_cfg, "rate_epic", 10.0)),
            "legendary": float(_cfg_val(pet_cfg, "rate_legendary", 1.0)),
            "mythic": float(_cfg_val(pet_cfg, "rate_mythic", 0.1)),
        }
        p_scale = max(50, min(200, int(_cfg_val(pet_cfg, "effect_scale_pct", 100))))
        c1 = int(_cfg_val(pet_cfg, "roll_1_cost", 1500))
        c10 = int(_cfg_val(pet_cfg, "roll_10_cost", 13500))

        # Xem chi tiết 1 Companion kèm ảnh minh họa đầy đủ
        if pet:
            pdef = PET_DEFS.get(str(pet).strip().lower())
            if pdef is None:
                await send_error(inter, f"Không tìm thấy Companion `{pet}` trong sổ tay.")
                return
            t_meta = PET_TIER_META[pdef.tier]
            fx_base = compute_pet_effects(pdef.id, 1, effect_scale_pct=p_scale)
            fx_max = compute_pet_effects(pdef.id, PET_MAX_LEVEL, effect_scale_pct=p_scale)
            desc = (
                f"*{pdef.lore}*\n\n"
                f"- **Bậc hiếm:** {t_meta['tag']} (`{rates[pdef.tier]:g}%`)\n"
                f"- **Hệ:** {PET_ARCHETYPE_LABELS.get(pdef.archetype, pdef.archetype)}\n"
                f"- **Chỉ số Lv.1 (`x1.00`):** {format_pet_stats_summary(fx_base)}\n"
                f"- **Chỉ số Lv.50 (`x2.00`):** {format_pet_stats_summary(fx_max)}"
            )
            if pdef.unique_skill:
                desc += f"\n- **Kỹ năng Mythic:** {MYTHIC_SKILL_DESCRIPTIONS.get(pdef.unique_skill, '')}"
            emb = make_embed(
                title=f"{t_meta['tag']} {pdef.name}",
                description=desc,
                color=t_meta["color"],
                image=pdef.image_url or None,
                requester=inter.author,
                footer=f"ID: {pdef.id} • Tổng {len(PET_DEFS)} Companion",
            )
            await inter.response.send_message(embed=emb)
            return

        target_tiers = [tier] if tier in PET_TIER_META else list(PET_TIER_META.keys())
        embeds: list[disnake.Embed] = []
        for t_key in target_tiers:
            t_meta = PET_TIER_META[t_key]
            tier_pids = [pid for pid in PET_ORDER if PET_DEFS[pid].tier == t_key]
            chunks = chunk_items(tier_pids, 8)
            for c_idx, pid_chunk in enumerate(chunks, start=1):
                lines: list[str] = []
                page_thumb = ""
                for pid in pid_chunk:
                    pdef = PET_DEFS[pid]
                    if not page_thumb and pdef.image_url:
                        page_thumb = pdef.image_url
                    fx_base = compute_pet_effects(pid, 1, effect_scale_pct=p_scale)
                    fx_max = compute_pet_effects(pid, PET_MAX_LEVEL, effect_scale_pct=p_scale)
                    sk_line = (
                        f"\n  ↳ *Skill:* {MYTHIC_SKILL_DESCRIPTIONS.get(pdef.unique_skill, '')}"
                        if pdef.unique_skill
                        else ""
                    )
                    lines.append(
                        f"- **{pdef.name}** (`{pid}`): {format_pet_stats_summary(fx_base, compact=True)} "
                        f"*(Lv.50: {format_pet_stats_summary(fx_max, compact=True)})*{sk_line}"
                    )
                emb = make_embed(
                    title=f"Sổ Tay Companion — {t_meta['tag']} ({rates[t_key]:g}%)",
                    description=(
                        f"Phí triệu hồi: **`{fmt_coins(c1)}`** / x1 • **`{fmt_coins(c10)}`** / x10 • "
                        f"Trang bị tối đa **3** Companion • Max **Lv.50** (`x2.00` chỉ số gốc).\n"
                        f"*Mẹo: chọn tham số `pet:` để xem ảnh minh họa chi tiết từng Companion.*\n\n"
                        + "\n".join(lines)
                    )[:4096],
                    color=t_meta["color"],
                    thumbnail=page_thumb or None,
                    requester=inter.author,
                    footer=f"Bậc {t_meta['name']} ({c_idx}/{len(chunks)}) • Tổng {len(PET_DEFS)} Companion",
                )
                embeds.append(emb)

        if len(embeds) == 1:
            await inter.response.send_message(embed=embeds[0])
        else:
            await inter.response.send_message(embed=embeds[0], view=EmbedPaginatorView(embeds, author_id=inter.author.id))

    @pet_group.sub_command(
        name="config",
        description="Xem hoặc chỉnh cấu hình Hệ thống Linh Thú & tỉ lệ Gacha (Admin)",
    )
    @commands.has_permissions(administrator=True)
    async def pet_config(
        self,
        inter: disnake.ApplicationCommandInteraction,
        setting: str = commands.Param(
            default=None,
            choices=PET_CONFIG_EDIT_CHOICES,
            description="Thông số muốn thay đổi (bỏ trống để xem; rate_common tự cân bằng)",
        ),
        value: str = commands.Param(default=None, description="Giá trị mới muốn đặt"),
    ):
        if inter.guild is None:
            await send_error(inter, "Lệnh này chỉ sử dụng trong server.")
            return
        if setting is None or value is None:
            cfg = config.get_setting("PET_CONFIG", {}) or {}
            lines = [f"- `{k}`: **{cfg.get(k)}**" for k in PET_CONFIG_KEYS]
            await inter.response.send_message(
                embed=info_embed("Cấu hình Linh Thú (/pet)", "\n".join(lines), requester=inter.author),
                ephemeral=True,
            )
            return

        if setting == "rate_common":
            await send_error(
                inter,
                "`rate_common` tự động cân bằng để tổng 5 bậc luôn đúng `100%`. "
                "Hãy chỉnh 1 trong 4 bậc (`rate_rare`, `rate_epic`, `rate_legendary`, `rate_mythic`) "
                "hoặc chỉnh đồng loạt trên Dashboard `/admin`.",
            )
            return

        full_path = PET_CONFIG_KEYS[setting]
        patch: dict[str, Any] = {full_path: value.strip()}
        rebalanced_common: float | None = None
        if setting in ("rate_rare", "rate_epic", "rate_legendary", "rate_mythic"):
            try:
                parsed_rate = float(value.strip())
            except ValueError:
                await send_error(inter, f"Giá trị tỉ lệ `{value}` không hợp lệ.")
                return
            if not math.isfinite(parsed_rate) or parsed_rate < 0.0 or parsed_rate > 100.0:
                await send_error(inter, f"Giá trị tỉ lệ `{value}` phải là số hữu hạn trong khoảng `0` đến `100`.")
                return
            cur_cfg = config.get_setting("PET_CONFIG", {}) or {}
            others = {
                "rate_rare": float(_cfg_val(cur_cfg, "rate_rare", 30.0)),
                "rate_epic": float(_cfg_val(cur_cfg, "rate_epic", 10.0)),
                "rate_legendary": float(_cfg_val(cur_cfg, "rate_legendary", 1.0)),
                "rate_mythic": float(_cfg_val(cur_cfg, "rate_mythic", 0.1)),
            }
            others[setting] = round(parsed_rate, 4)
            rem_common = round(100.0 - sum(others.values()), 4)
            if rem_common < 0.0:
                await send_error(
                    inter,
                    f"Tổng 4 bậc hiếm mới là `{sum(others.values()):.2f}%` vượt quá `100%`. Hãy giảm bậc khác trước.",
                )
                return
            patch["PET_CONFIG.rate_common"] = str(rem_common)
            rebalanced_common = rem_common

        try:
            changes = await asyncio.to_thread(config.update_config_patch, patch)
        except (ValueError, TypeError) as exc:
            await send_error(inter, f"Giá trị không hợp lệ cho `{setting}`: {exc}")
            return

        for ch in changes:
            await emit_log(
                self.bot,
                guild_id=inter.guild.id,
                category="config",
                action="config_update",
                level="info",
                source="discord",
                actor=inter.author,
                channel=inter.channel,
                title=f"Cập nhật cấu hình ({ch['key']})",
                summary=f"{inter.author.display_name} đổi `{ch['key']}` từ `{ch['old']}` -> `{ch['new']}` qua `/pet config`.",
                details={"key": ch["key"], "before": ch["old"], "after": ch["new"]},
                send_to_discord=False,
                respect_ignore_user=False,
            )

        extra = (
            f"\n*(Đã tự cân bằng `PET_CONFIG.rate_common` = **{rebalanced_common:g}%** để tổng 5 bậc đúng `100%`.)*"
            if rebalanced_common is not None
            else ""
        )
        await inter.response.send_message(
            embed=success_embed(
                "Đã cập nhật cấu hình Linh Thú",
                f"`{full_path}` = **{config.get_nested(full_path)}** *(đồng bộ ngay với Dashboard `/admin`)*{extra}",
                requester=inter.author,
            ),
            ephemeral=True,
        )

    @pet_config.error
    async def pet_config_error(self, inter: disnake.ApplicationCommandInteraction, error):
        if isinstance(error, commands.MissingPermissions):
            await send_error(inter, "Bạn cần quyền `Administrator` để dùng lệnh này.", title="Thiếu quyền hạn")
        else:
            await send_error(inter, f"Đã xảy ra lỗi: `{error}`")


def setup(bot: commands.Bot):
    bot.add_cog(PetCommands(bot))
