"""Unit tests for Phase 2 Update: 60-Companion Pool, 3 Slots, Lv50, Synergies, Mythic Skills & Companion Stories."""

from __future__ import annotations

import os
import random
import tempfile
import time
import unittest
from unittest.mock import patch

from pve.combat.engine import _apply_damage_to_enemy, _check_player_low_hp_and_lethal, calc_hit_damage
from pve.combat.model import BattleState, Combatant
from pve.stats import aggregate_character_stats
from utils.economy_db import EconomyDB, EconomyError
from utils.story_pet_data import (
    PET_DEFS,
    PET_DRIVE_IMAGE_IDS,
    PET_MAX_LEVEL,
    PETS_BY_TIER,
    compute_pet_effects,
    compute_pet_multiplier,
    get_pet_image_url,
)


class Phase2CompanionsTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmpdir.name, "test_phase2.db")
        self.db = EconomyDB(self.db_path)
        self.gid = 88001

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_57_companion_pool_quota_artwork_and_lv50_scaling(self):
        self.assertEqual(len(PET_DEFS), 57)
        self.assertEqual(len(PETS_BY_TIER["common"]), 20)
        self.assertEqual(len(PETS_BY_TIER["rare"]), 15)
        self.assertEqual(len(PETS_BY_TIER["epic"]), 9)
        self.assertEqual(len(PETS_BY_TIER["legendary"]), 8)
        self.assertEqual(len(PETS_BY_TIER["mythic"]), 5)
        self.assertEqual(len(PET_DRIVE_IMAGE_IDS), 46)
        self.assertTrue(get_pet_image_url("acid").startswith("https://lh3.googleusercontent.com/d/"))
        self.assertEqual(PET_DEFS["acid"].image_url, get_pet_image_url("acid"))

        # Verify Linh Thảo Đồng Hành shop item is seeded and usable
        self.db.seed_default_shop_items(self.gid)
        shop_codes = {it["effect_code"]: it for it in self.db.list_shop_items(self.gid)}
        self.assertIn("linh_thao_dong_hanh", shop_codes)
        self.assertEqual(shop_codes["linh_thao_dong_hanh"]["effect_meta"]["pet_exp"], 250)

        self.assertAlmostEqual(compute_pet_multiplier(1), 1.0, places=4)
        self.assertAlmostEqual(compute_pet_multiplier(2), 1.02, places=4)
        self.assertAlmostEqual(compute_pet_multiplier(PET_MAX_LEVEL), 2.0, places=4)

        fx1 = compute_pet_effects("indescribable_distance", 1)
        fx50 = compute_pet_effects("indescribable_distance", 50)
        self.assertAlmostEqual(fx50["atk_pct"], fx1["atk_pct"] * 2.0, places=2)
        self.assertAlmostEqual(fx50["cdmg_pct"], fx1["cdmg_pct"] * 2.0, places=2)

    def test_3_slots_duplicate_equip_and_nghich_thien_synergies(self):
        uid = 501
        now = int(time.time())
        with self.db._lock, self.db._connect(write=True) as conn:
            self.db._ensure_pet_profile_row(conn, str(self.gid), str(uid), now)
            conn.execute(
                "INSERT INTO user_pets (guild_id, user_id, pet_id, level, exp, stars, count, obtained_at, updated_at) VALUES (?, ?, 'olaf', 1, 0, 1, 3, ?, ?)",
                (str(self.gid), str(uid), now, now),
            )
            conn.execute(
                "INSERT INTO user_pets (guild_id, user_id, pet_id, level, exp, stars, count, obtained_at, updated_at) VALUES (?, ?, 'dan_chu', 1, 0, 1, 1, ?, ?)",
                (str(self.gid), str(uid), now, now),
            )
            conn.execute(
                "INSERT INTO user_pets (guild_id, user_id, pet_id, level, exp, stars, count, obtained_at, updated_at) VALUES (?, ?, 'bihyung', 1, 0, 1, 1, ?, ?)",
                (str(self.gid), str(uid), now, now),
            )

        # Equip 3 different tiers: Common (olaf) + Rare (dan_chu) + Epic (bihyung)
        self.db.equip_pet(self.gid, uid, "olaf")
        self.db.equip_pet(self.gid, uid, "dan_chu")
        bag = self.db.equip_pet(self.gid, uid, "bihyung")
        self.assertEqual(len(bag["equipped_pet_ids"]), 3)
        base_work = bag["bonuses"]["pet_work_pct"]
        self.assertAlmostEqual(base_work, 3.0 + 4.0 + 5.0, places=2)

        # Add Chung Tay Góp Sức (+30% for 3 different tiers)
        with self.db._lock, self.db._connect(write=True) as conn:
            conn.execute(
                "INSERT INTO user_destinies (guild_id, user_id, layer, slot_idx, destiny_code, rarity, locked, expires_at, created_at) VALUES (?, ?, 'breakthrough', 0, 'chung_tay_gop_suc', 'purple', 0, 0, ?)",
                (str(self.gid), str(uid), now),
            )
        self.db._invalidate_mod_cache(str(self.gid), str(uid))
        b_diff = self.db.get_pet_bonuses(self.gid, uid)
        self.assertEqual(b_diff["synergy_pct"], 30)
        self.assertGreater(b_diff["pet_work_pct"], base_work)

        # Equip 3 identical copies of olaf -> Chiến Hữu Tốt Nhất (+30%)
        self.db.equip_pet(self.gid, uid, "clear")
        self.db.equip_pet(self.gid, uid, "olaf", slot=1)
        self.db.equip_pet(self.gid, uid, "olaf", slot=2)
        self.db.equip_pet(self.gid, uid, "olaf", slot=3)
        with self.db._lock, self.db._connect(write=True) as conn:
            conn.execute("DELETE FROM user_destinies WHERE guild_id = ? AND user_id = ?", (str(self.gid), str(uid)))
            conn.execute(
                "INSERT INTO user_destinies (guild_id, user_id, layer, slot_idx, destiny_code, rarity, locked, expires_at, created_at) VALUES (?, ?, 'breakthrough', 0, 'chien_huu_tot_nhat', 'orange', 0, 0, ?)",
                (str(self.gid), str(uid), now),
            )
        self.db._invalidate_mod_cache(str(self.gid), str(uid))
        b_trio = self.db.get_pet_bonuses(self.gid, uid)
        self.assertEqual(b_trio["synergy_pct"], 30)
        self.assertAlmostEqual(b_trio["pet_work_pct"], 3.0 * 1.3 * 3, places=1)

        # Cặp Đôi Hoàn Hảo caps slots at 2 and gives +75% for 2 identical pets
        with self.db._lock, self.db._connect(write=True) as conn:
            conn.execute("DELETE FROM user_destinies WHERE guild_id = ? AND user_id = ?", (str(self.gid), str(uid)))
            conn.execute(
                "INSERT INTO user_destinies (guild_id, user_id, layer, slot_idx, destiny_code, rarity, locked, expires_at, created_at) VALUES (?, ?, 'breakthrough', 0, 'cap_doi_hoan_hao', 'orange', 0, 0, ?)",
                (str(self.gid), str(uid), now),
            )
        self.db._invalidate_mod_cache(str(self.gid), str(uid))
        b_duo = self.db.get_pet_bonuses(self.gid, uid)
        self.assertEqual(b_duo["max_slots"], 2)
        self.assertEqual(b_duo["synergy_pct"], 75)
        with self.assertRaises(EconomyError):
            self.db.equip_pet(self.gid, uid, "olaf", slot=3)

    def test_acid_tenth_roll_x5_and_companion_stories_unlock(self):
        uid = 502
        now = int(time.time())
        self.db.credit(self.gid, uid, 100000, tx_type="test", source="test")
        with self.db._lock, self.db._connect(write=True) as conn:
            self.db._ensure_pet_profile_row(conn, str(self.gid), str(uid), now)
            conn.execute(
                "INSERT INTO user_pets (guild_id, user_id, pet_id, level, exp, stars, count, obtained_at, updated_at) VALUES (?, ?, 'acid', 1, 0, 1, 1, ?, ?)",
                (str(self.gid), str(uid), now, now),
            )
            conn.execute(
                "UPDATE user_pet_profile SET equipped_pet_id = 'acid', equipped_pets_json = '[\"acid\"]', total_rolls = 9 WHERE guild_id = ? AND user_id = ?",
                (str(self.gid), str(uid)),
            )

        seen_cfgs: list[dict] = []

        def _spy_tier(*, cfg=None, **kwargs):
            seen_cfgs.append(dict(cfg or {}))
            return "legendary"

        # 10th roll with Acid equipped -> rate_legendary (1.0 * 5 = 5.0) and rate_mythic (0.1 * 5 = 0.5)
        with patch("utils.economy_db.roll_single_pet_tier", side_effect=_spy_tier):
            res1 = self.db.roll_pets(self.gid, uid, count=1)
        self.assertAlmostEqual(seen_cfgs[0]["rate_legendary"], 5.0, places=3)
        self.assertAlmostEqual(seen_cfgs[0]["rate_mythic"], 0.5, places=3)
        # Owned 1 mythic (acid) -> unlocks Lời Thề Không Phai tier 2 (-150 SC/pull)
        self.assertIn("loi_the_khong_phai", {u["story_id"] for u in res1["story_unlocks"]})

        # Next x10 roll costs 13500 - 1500 = 12000 and unlocks Ngọn Cờ Quy Tụ (>= 2 Leg+ in x10)
        with patch("utils.economy_db.roll_single_pet_tier", return_value="legendary"):
            res10 = self.db.roll_pets(self.gid, uid, count=10)
        self.assertEqual(res10["cost"], 12000)
        self.assertIn("ngon_co_quy_tu", {u["story_id"] for u in res10["story_unlocks"]})

    def test_mythic_combat_skills_in_pve_engine(self):
        # 1. Final Dragon of Apocalypse: first skill guaranteed crit + CDMG += 2 * CRIT
        stats = aggregate_character_stats(
            10,
            "kiem_tu",
            [],
            pet_bonuses={
                "atk_pct": 10.0,
                "hp_pct": 10.0,
                "def_pct": 0.0,
                "spd": 4.0,
                "crit_pct": 20.0,
                "cdmg_pct": 20.0,
                "active_skills": [
                    "crit_ramp",
                    "first_skill_guaranteed_crit",
                    "execute_below_5pct",
                    "revive_1hp",
                ],
            },
        )
        self.assertIn("pet_skill_crit_ramp", stats.effect_codes)
        p = Combatant(
            name="P",
            level=10,
            max_hp=1000,
            cur_hp=1000,
            atk=100,
            def_=20,
            spd=100,
            crit=25.0,
            cdmg=150.0,
            effect_codes=list(stats.effect_codes),
        )
        e = Combatant(name="E", level=10, max_hp=1000, cur_hp=1000, atk=50, def_=10, spd=90)
        st = BattleState(mode="boss", player=p, enemy=e)

        dmg_skill, is_c = calc_hit_damage(p, e, 1.0, random.Random(1), is_skill=True, use_variance=False)
        self.assertTrue(is_c)
        self.assertTrue(p.pet_first_skill_used)

        # 2. Indescribable Distance: crit increments crit_ramp_stacks up to 10
        _apply_damage_to_enemy(st, 100, is_crit=True, rng=random.Random(1))
        self.assertEqual(p.pet_crit_ramp_stacks, 1)

        # 3. Divine Skull of Indulgence: execute enemy below 5% HP (non-raid)
        e.cur_hp = 40  # 4% of 1000
        _apply_damage_to_enemy(st, 1, is_crit=False, rng=random.Random(1))
        self.assertEqual(e.cur_hp, 0)
        self.assertEqual(st.status, "won")

        # 4. Ma Trận Điều Hành Vĩnh Cửu: revive with 1 HP once per battle
        st2 = BattleState(mode="boss", player=p, enemy=Combatant(name="E2", level=10, max_hp=1000, cur_hp=1000, atk=50, def_=10, spd=90))
        p.cur_hp = -50
        p.revive_used = False
        died = _check_player_low_hp_and_lethal(st2)
        self.assertFalse(died)
        self.assertEqual(p.cur_hp, 1)
        self.assertTrue(p.revive_used)


if __name__ == "__main__":
    unittest.main()
