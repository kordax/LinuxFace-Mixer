import unittest

from openface_mixer import APP_ID, APP_NAME, __version__, config, devices, fireface802 as ff802
from openface_mixer import model as m, ucx2


def regs(words):
    return {w >> 16 & 0x7FFF: w & 0xFFFF for w in words if w}


class IdentityTest(unittest.TestCase):
    def test_linuxface_mixer_identity(self):
        self.assertEqual(APP_NAME, "LinuxFace Mixer")
        self.assertEqual(APP_ID, "linuxface-mixer")
        self.assertEqual(__version__, "0.5.0")


class CommandTest(unittest.TestCase):
    def test_commands(self):
        s = ucx2.default_settings()
        s["in"]["phase"][9] = True
        s["in"]["gain"][0] = 80.0                  # mic clamped to 75 dB
        s["in"]["gain"][2] = 28.0                  # inst clamped to 24 dB
        s["in"]["gain"][4] = 15.0                  # line clamped to 12 dB
        s["in"]["p48"][1] = True
        s["in"]["level"][0] = 1                    # AN 3 at +19 dBu
        s["in"]["hiz"][1] = True
        s["in"]["ms_proc"][0] = True
        s["out"]["level"][6] = 1                   # phones high
        s["out"]["balance"][0] = -50
        s["out"]["loopback"][6] = True             # state only; must NOT write +0x0A
        s["out"]["loopback"][0] = True             # state only; +0x0A stays 0 (crossfeed off)
        s["out"]["crossfeed"][6] = 3               # real hardware register +0x0A
        s["out"]["mono"][2] = True                 # state only; must NOT write +0x06
        s.update(clock="aes", clock_edited=True, opt_out="spdif")
        cmds = ucx2.usb_commands(s)
        for word in (0x02470001, 0x000802EE, 0x008800F0, 0x01080078, 0x00490001, 0x00890001,
                     0x00CB0001, 0x00060001, 0x06890001, 0x0501FFCE, 0x068A0003, 0x050A0000,
                     0x30640003, 0x30780001, 0x307B0000, 0x30000000, 0x30140000,
                     0x0503FD76, 0x34010000, 0x004F0000):
            self.assertIn(word, cmds, hex(word))
        r = regs(cmds)
        # C3: OUT_MUTE (0x02) must NOT be hardcoded by usb_commands (engine owns it atomically)
        for c in range(ucx2.N_OUT):
            self.assertNotIn((ucx2.OUT_CH + c) << 6 | ucx2.OUT_MUTE, r)
            # Output offset 0x06 is unknown in oscmix; must NOT be written for mono
            self.assertNotIn((ucx2.OUT_CH + c) << 6 | 0x06, r)
        # Input offset 0x05 is playchan, not ms_proc
        for c in range(ucx2.N_IN):
            self.assertNotIn(c << 6 | ucx2.IN_PLAYCHAN, r)
        self.assertLessEqual(len(cmds), config.N_DEV_CMD)   # the engine's dev_cmd slots

    def test_gain_max_split_mic_inst_line(self):
        self.assertEqual(ucx2.MIC_GAIN_MAX_DB, 75.0)
        self.assertEqual(ucx2.INST_GAIN_MAX_DB, 24.0)
        self.assertEqual(ucx2.LINE_GAIN_MAX_DB, 12.0)
        for c in (0, 1):
            self.assertEqual(ucx2.gain_max(c), 75.0)
        for c in (2, 3):
            self.assertEqual(ucx2.gain_max(c), 24.0)
        for c in (4, 5, 6, 7):
            self.assertEqual(ucx2.gain_max(c), 12.0)

    def test_clock_not_emitted_until_clock_edited(self):
        s = ucx2.default_settings()
        self.assertFalse(ucx2.config_ready(s))
        self.assertNotIn(ucx2.REG_CLOCK, regs(ucx2.usb_commands(s)))

        # follow_unit updates stored clock without arming config_ready
        word = ff802.USB_STATUS_VALID | (2 << 8) | 3        # 48 kHz, AES
        self.assertTrue(ucx2.follow_unit(s, word))
        self.assertEqual(s["clock"], "aes")
        self.assertFalse(ucx2.config_ready(s))
        self.assertNotIn(ucx2.REG_CLOCK, regs(ucx2.usb_commands(s)))

        # Explicitly editing clock arms config_ready and appends REG_CLOCK without shifting slots
        before = ucx2.usb_commands(s)
        s["clock"] = "word"
        s["clock_edited"] = True
        self.assertTrue(ucx2.config_ready(s))
        after = ucx2.usb_commands(s)
        self.assertEqual(after[:-1], before)
        self.assertEqual(after[-1], 0x30640001)
        # follow_unit will no longer overwrite an explicitly edited clock
        self.assertFalse(ucx2.follow_unit(s, word))
        self.assertEqual(s["clock"], "word")

    def test_hw_edited_false_emits_only_cc_mix_zero(self):
        dev = devices.DEVICES["ucx2"]
        st = m.default_state(3)
        dev.upgrade_settings(st)
        self.assertTrue(st["hw"]["hw_edited"])

        # First-launch adoption mode: hw_edited=False emits ONLY REG_CC_MIX=0
        st["hw"]["hw_edited"] = False
        st["hw"]["in"]["gain"][0] = 35.0
        st["hw"]["in"]["p48"][0] = True
        st["hw"]["in"]["hiz"][0] = True
        st["hw"]["out"]["level"][6] = 1
        st["hw"]["fx"]["in"][0]["eq"] = True
        st["hw"]["fx"]["room"][0]["on"] = True

        cfg, cmds = dev.device_words(st)
        self.assertEqual(cfg, 0)
        self.assertEqual(cmds, [ff802.reg_cmd(ucx2.REG_CC_MIX, 0)])
        self.assertEqual(ucx2.usb_commands(st["hw"], st), [0x307B0000])

        # upgrade_settings preserves explicit False and True, defaults missing/bad to True
        self.assertFalse(ucx2.upgrade_settings(st["hw"])["hw_edited"])
        self.assertTrue(ucx2.upgrade_settings({})["hw_edited"])
        self.assertTrue(ucx2.upgrade_settings({"hw_edited": 0})["hw_edited"])

        # Once user edits hardware (hw_edited=True), all commands emit normally
        st["hw"]["hw_edited"] = True
        cfg2, cmds2 = dev.device_words(st)
        self.assertEqual(cfg2, 0)
        self.assertGreater(len(cmds2), 100)
        r = regs(cmds2)
        self.assertEqual(r[ucx2.REG_CC_MIX], 0)
        self.assertEqual(r[0 << 6 | ucx2.IN_GAIN], 350)
        self.assertEqual(r[0 << 6 | ucx2.IN_48V_LEVEL], 1)
        self.assertEqual(r[2 << 6 | ucx2.IN_HIZ], 1)
        self.assertEqual(r[(ucx2.OUT_CH + 6) << 6 | ucx2.OUT_LEVEL], 1)

    def test_linked_input_pair_mirrors_preamp_and_48v_to_right_channel(self):
        st = m.default_state(3)
        s = ucx2.default_settings()
        # Right channel had live 48V, gain and autoset before link; left has 48V off
        s["in"]["p48"] = [False, True]
        s["in"]["gain"][0], s["in"]["gain"][1] = 20.0, 50.0
        s["in"]["autoset"][0], s["in"]["autoset"][1] = True, False
        s["in"]["ms_proc"][0], s["in"]["ms_proc"][1] = True, False
        s["in"]["phase"][0], s["in"]["phase"][1] = False, True  # phase stays per-side
        # Pair 1 (AN 3/4): Hi-Z and level
        s["in"]["hiz"] = [True, False]
        s["in"]["level"][0], s["in"]["level"][1] = 1, 0

        st["stereo"]["in"][0] = True
        st["stereo"]["in"][1] = True
        r = regs(ucx2.usb_commands(s, st))
        # AN 2 (ch 1) mirrors AN 1 (ch 0): 48V is OFF (no hidden live 48V!), gain=20 dB
        self.assertEqual(r[0 << 6 | ucx2.IN_48V_LEVEL], 0)
        self.assertEqual(r[1 << 6 | ucx2.IN_48V_LEVEL], 0)
        self.assertEqual(r[1 << 6 | ucx2.IN_GAIN], 200)
        self.assertEqual(r[1 << 6 | ucx2.IN_AUTOSET], 1)
        self.assertEqual(r[1 << 6 | ucx2.IN_MS_PROC], 1)
        # Phase remains independent per side
        self.assertEqual(r[0 << 6 | ucx2.IN_PHASE], 0)
        self.assertEqual(r[1 << 6 | ucx2.IN_PHASE], 1)
        # AN 4 (ch 3) mirrors AN 3 (ch 2): Hi-Z and level
        self.assertEqual(r[3 << 6 | ucx2.IN_HIZ], 1)
        self.assertEqual(r[3 << 6 | ucx2.IN_48V_LEVEL], 1)
        # Stored right-channel settings remain untouched for unlink
        self.assertEqual(s["in"]["p48"], [False, True])
        self.assertEqual(s["in"]["gain"][1], 50.0)
        st["stereo"]["in"][0] = False
        r_unlinked = regs(ucx2.usb_commands(s, st))
        self.assertEqual(r_unlinked[1 << 6 | ucx2.IN_48V_LEVEL], 1)
        self.assertEqual(r_unlinked[1 << 6 | ucx2.IN_GAIN], 500)

    def test_no_command_is_an_empty_slot(self):
        """The engine skips a 0 word. Input 1's mute, register 0 = 0, is sent with its parity
        bit (which the engine puts on the wire in any case) so that it goes out too."""
        s = ucx2.default_settings()
        cmds = ucx2.usb_commands(s)
        self.assertNotIn(0, cmds)
        self.assertEqual(len(cmds), len(set(cmds)))
        self.assertIn(0x80000000, cmds)                     # AN 1 mute off
        self.assertIn(0x00400000, cmds)                     # AN 2: odd parity as it is
        for c in range(ucx2.N_IN):
            word = c << 6 << 16                             # mute off, as it was sent before
            self.assertIn(ff802.with_parity(word), cmds, hex(word))
        # the engine's ff802_parity() drops bit 31 and sets it again: the same on the wire
        self.assertEqual(ff802.with_parity(0x80000000), ff802.with_parity(0))

    def test_the_inst_rule_is_the_802s(self):
        """The 802 drops a stored 48V where Inst is on. The UCX II has no Inst: a stray key in
        its state must not switch AN 1/2's 48V off."""
        s = ucx2.default_settings()
        s["in"]["p48"] = [True, True]
        s["in"]["inst"] = [True, True]
        self.assertEqual(ucx2.upgrade_settings(s)["in"]["p48"], [True, True])
        s["in"]["inst"] = 1
        self.assertEqual(ucx2.upgrade_settings(s)["in"]["p48"], [True, True])

    def test_status(self):
        st = ucx2.decode_usb_status(0x80000000 | 5 << 8 | 4)
        self.assertEqual((st["rate"], st["source"]), (96000, "Optical"))

    def test_apply_hw_event(self):
        st = m.default_state(3)
        devices.DEVICES["ucx2"].upgrade_settings(st)

        # Clock, rate, DSP load
        self.assertEqual(ucx2.apply_hw_event(st, ucx2.REG_CLOCK, 3), (True, "clock", None))
        self.assertEqual(st["hw"]["clock"], "aes")
        self.assertEqual(ucx2.apply_hw_event(st, ucx2.REG_CLOCK, 3), (False, "clock", None))
        self.assertEqual(ucx2.apply_hw_event(st, ucx2.REG_RATE, 2), (True, "rate", 48000))
        self.assertEqual(st["hw_rate"], 48000)
        self.assertEqual(ucx2.apply_hw_event(st, ucx2.REG_DSP_LOAD, 0x2406),
                         (True, "dsp_load", 0x2406))
        self.assertEqual(st["hw_dsp_load"], 0x2406)

        # Input mute, FX send, stereo link, gain, 48V, level, hiz, autoset, ms_proc, phase
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_MUTE, 1), (True, "in_mute", 0))
        self.assertTrue(st["mute"]["in"][0])
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_MUTE, 1), (False, "in_mute", 0))
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_FX_SEND, (-125) & 0xFFFF),
                         (True, "in_fx_send", 0))
        self.assertAlmostEqual(st["hw"]["fx"]["send"]["in"][0], -12.5, places=1)
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_FX_SEND, (-650) & 0xFFFF),
                         (True, "in_fx_send", 0))
        self.assertIsNone(st["hw"]["fx"]["send"]["in"][0])
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_STEREO, 1),
                         (True, "in_stereo", 0))
        self.assertTrue(st["stereo"]["in"][0])
        # Odd channel IN_STEREO does not overwrite the even-channel pair link
        self.assertEqual(ucx2.apply_hw_event(st, 1 << 6 | ucx2.IN_STEREO, 0),
                         (False, None, None))
        self.assertTrue(st["stereo"]["in"][0])
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_GAIN, 355), (True, "in", 0))
        self.assertEqual(st["hw"]["in"]["gain"][0], 35.5)
        self.assertEqual(ucx2.apply_hw_event(st, 1 << 6 | ucx2.IN_48V_LEVEL, 1), (True, "in", 1))
        self.assertTrue(st["hw"]["in"]["p48"][1])
        self.assertEqual(ucx2.apply_hw_event(st, 2 << 6 | ucx2.IN_48V_LEVEL, 1), (True, "in", 2))
        self.assertEqual(st["hw"]["in"]["level"][0], 1)
        self.assertEqual(ucx2.apply_hw_event(st, 2 << 6 | ucx2.IN_HIZ, 1), (True, "in", 2))
        self.assertTrue(st["hw"]["in"]["hiz"][0])
        self.assertEqual(ucx2.apply_hw_event(st, 3 << 6 | ucx2.IN_AUTOSET, 1), (True, "in", 3))
        self.assertTrue(st["hw"]["in"]["autoset"][3])
        self.assertEqual(ucx2.IN_PLAYCHAN, 0x05)
        self.assertEqual(ucx2.IN_MS_PROC, 0x06)
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_PLAYCHAN, 1),
                         (False, None, None))
        self.assertFalse(st["hw"]["in"]["ms_proc"][0])
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | ucx2.IN_MS_PROC, 1), (True, "in", 0))
        self.assertTrue(st["hw"]["in"]["ms_proc"][0])
        self.assertEqual(ucx2.apply_hw_event(st, 5 << 6 | ucx2.IN_PHASE, 1), (True, "in", 5))
        self.assertTrue(st["hw"]["in"]["phase"][5])

        # Output volume (live PH 7 read 0xFFAB = -8.5 dB, -650 = off), balance, crossfeed, volcal
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_VOL, 0xFFAB),
                         (True, "out_vol", 6))
        self.assertEqual(st["out"][3]["gain"], -8.5)
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_VOL, 0xFD76),
                         (True, "out_vol", 6))
        self.assertIsNone(st["out"][3]["gain"])
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 0) << 6 | ucx2.OUT_BALANCE, 0xFFCE),
                         (True, "out", 0))
        self.assertEqual(st["hw"]["out"]["balance"][0], -50)
        self.assertEqual(ucx2.OUT_CROSSFEED, 0x0A)
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_CROSSFEED, 3),
                         (True, "out", 6))
        self.assertEqual(st["hw"]["out"]["crossfeed"][6], 3)
        self.assertFalse(st["hw"]["out"]["loopback"][6])
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_CROSSFEED, 6),
                         (False, None, None))
        self.assertEqual(st["hw"]["out"]["crossfeed"][6], 3)
        # Unknown output offset 0x06 must NOT modify mono
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 2) << 6 | 0x06, 0),
                         (False, None, None))
        self.assertFalse(st["hw"]["out"]["mono"][2])
        # Live PH 7/8 volcal read 0xFDDA = -550 -> -5.50 dB
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_VOLCAL, 0xFDDA),
                         (True, "room", 6))
        self.assertEqual(st["hw"]["fx"]["room"][6]["volcal"], -5.5)

        # Output FX return and stereo link
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_FX_RETURN,
                                             (-90) & 0xFFFF),
                         (True, "out_fx_return", 6))
        self.assertAlmostEqual(st["hw"]["fx"]["ret"][6], -9.0, places=1)
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_FX_RETURN,
                                             (-650) & 0xFFFF),
                         (True, "out_fx_return", 6))
        self.assertIsNone(st["hw"]["fx"]["ret"][6])
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 6) << 6 | ucx2.OUT_STEREO, 0),
                         (True, "out_stereo", 6))
        self.assertFalse(st["hw"]["out"]["stereo"][3])

        # Mixer crosspoints: stereo playback PB 1/2 -> PH 7/8 at -6.0 dB (0x4000)
        self.assertEqual(ucx2.apply_hw_event(st, 0x4000 + 0x40 * 6 + 0x20, 0x4000),
                         (True, "mix", (6, "play", 0)))
        self.assertAlmostEqual(st["sends"]["play"][0][3][0], -6.0, places=1)
        # Cross-side zero on stereo-linked playback must not clobber the direct send
        self.assertEqual(ucx2.apply_hw_event(st, 0x4000 + 0x40 * 7 + 0x20, 0),
                         (False, None, None))
        self.assertAlmostEqual(st["sends"]["play"][0][3][0], -6.0, places=1)
        # Mono input (AN 3, unlinked) -> AN 1/2 centered at 0 dB (~0.7071 each side = 0x8B50)
        st["stereo"]["in"][1] = False
        self.assertEqual(ucx2.apply_hw_event(st, 0x4000 + 0x40 * 0 + 2, 0x8B50),
                         (True, "mix", (0, "in", 2)))
        self.assertEqual(ucx2.apply_hw_event(st, 0x4000 + 0x40 * 1 + 2, 0x8B50),
                         (True, "mix", (1, "in", 2)))
        self.assertAlmostEqual(st["sends"]["in"][2][0][0], 0.0, places=1)
        self.assertAlmostEqual(st["sends"]["in"][2][0][1], 0.0, places=2)

    def test_apply_hw_event_readback_protection_and_fx(self):
        st = m.default_state(3)
        devices.DEVICES["ucx2"].upgrade_settings(st)

        # Muted output ignores incoming OUT_VOL <= VOL_MIN (-inf) so stored gain survives
        st["out"][0]["gain"] = -8.5
        st["out"][0]["mute"] = True
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 0) << 6 | ucx2.OUT_VOL, 0xFD76),
                         (False, None, None))
        self.assertEqual(st["out"][0]["gain"], -8.5)

        # protected_outputs blocks OUT_VOL, OUT_MUTE and mix crosspoint readback
        st["out"][1]["gain"] = -3.0
        st["out"][1]["mute"] = False
        st["sends"]["play"][0][1] = [0.0, 0.0]
        self.assertEqual(
            ucx2.apply_hw_event(st, (ucx2.OUT_CH + 2) << 6 | ucx2.OUT_VOL, 0xFD76,
                                protected_outputs={1}),
            (False, None, None),
        )
        self.assertEqual(
            ucx2.apply_hw_event(st, (ucx2.OUT_CH + 2) << 6 | ucx2.OUT_MUTE, 1,
                                protected_outputs={1}),
            (False, None, None),
        )
        self.assertEqual(
            ucx2.apply_hw_event(st, 0x4000 + 0x40 * 2 + 0x20, 0x4000,
                                protected_outputs={1}),
            (False, None, None),
        )
        self.assertEqual(st["out"][1]["gain"], -3.0)
        self.assertFalse(st["out"][1]["mute"])
        self.assertEqual(st["sends"]["play"][0][1], [0.0, 0.0])

        # cr_attenuated blocks Dim/Mono/Talkback OUT_VOL and crosspoints
        st["out"][2]["gain"] = -5.0
        st["sends"]["play"][0][2] = [0.0, 0.0]
        self.assertEqual(
            ucx2.apply_hw_event(st, (ucx2.OUT_CH + 4) << 6 | ucx2.OUT_VOL, (-250) & 0xFFFF,
                                cr_attenuated=True),
            (False, None, None),
        )
        self.assertEqual(
            ucx2.apply_hw_event(st, 0x4000 + 0x40 * 4 + 0x20, 0x4000,
                                cr_attenuated=True),
            (False, None, None),
        )
        self.assertEqual(st["out"][2]["gain"], -5.0)
        self.assertEqual(st["sends"]["play"][0][2], [0.0, 0.0])

        # Stereo crosspoint readback skipped when width != 1.0 or pan != 0.0
        st["stereo"]["play"][0] = True
        st["play_width"][0] = 0.0
        st["sends"]["play"][0][3] = [-2.0, 0.0]
        self.assertEqual(
            ucx2.apply_hw_event(st, 0x4000 + 0x40 * 6 + 0x20, 0x4000),
            (False, None, None),
        )
        self.assertEqual(st["sends"]["play"][0][3], [-2.0, 0.0])
        st["play_width"][0] = 1.0
        st["sends"]["play"][0][3] = [-2.0, -0.5]
        self.assertEqual(
            ucx2.apply_hw_event(st, 0x4000 + 0x40 * 6 + 0x20, 0x4000),
            (False, None, None),
        )
        self.assertEqual(st["sends"]["play"][0][3], [-2.0, -0.5])

        # Strip FX (Low Cut, EQ, Dynamics), global Reverb/Echo decode cleanly; Room EQ ignored safely
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | 0x0F, 1), (True, "in_fx", 0))
        self.assertTrue(st["hw"]["fx"]["in"][0]["eq"])
        self.assertEqual(ucx2.apply_hw_event(st, 0 << 6 | 0x11, (-45) & 0xFFFF),
                         (True, "in_fx", 0))
        self.assertAlmostEqual(st["hw"]["fx"]["in"][0]["eq_g1"], -4.5, places=1)
        self.assertEqual(ucx2.apply_hw_event(st, (ucx2.OUT_CH + 2) << 6 | 0x1B, 1),
                         (True, "out_fx", 2))
        self.assertTrue(st["hw"]["fx"]["out"][2]["dyn"])
        self.assertEqual(ucx2.apply_hw_event(st, 0x3000, 1), (True, "reverb", None))
        self.assertTrue(st["hw"]["fx"]["reverb"]["on"])
        self.assertEqual(ucx2.apply_hw_event(st, 0x3016, 450), (True, "echo", None))
        self.assertAlmostEqual(st["hw"]["fx"]["echo"]["delay"], 0.45, places=3)
        self.assertEqual(ucx2.apply_hw_event(st, 0x35D0, 1), (False, None, None))
        self.assertEqual(ucx2.apply_hw_event(st, 0x3401, 1), (False, None, None))


class LayoutTest(unittest.TestCase):
    def test_layout(self):
        self.assertEqual(ucx2.channels("in", 1), list(range(20)))
        self.assertEqual(ucx2.channels("in", 2), list(range(16)))
        self.assertEqual(ucx2.channels("out", 4), list(range(14)))
        self.assertEqual(ucx2.channels("in", 4), list(range(14)))
        self.assertEqual([ucx2.pair_label("out", c) for c in (0, 6, 8, 10, 12)],
                         ["AN 1/2", "PH 7/8", "SPDIF", "AES", "A 1/2"])
        self.assertTrue(ucx2.channel_settings_active(
            {"in": {"phase": [False] * 20, "gain": [0.0] * 8, "p48": [True, False],
                    "level": [0] * 6, "hiz": [False, False]}}, "in", 0))

    def test_device(self):
        dev = devices.DEVICES["ucx2"]
        self.assertEqual((dev.family, dev.bus, dev.phones_pair(1)), ("latter", "USB", 3))
        self.assertTrue(dev.supports_width)
        self.assertTrue(dev.supports_global_fx)
        self.assertTrue(dev.supports_loopback)
        self.assertTrue(dev.supports_crossfeed)
        self.assertTrue(dev.supports_pre_post_meters)
        # Defaults on base Device remain False for interfaces without those capabilities
        digi = devices.DEVICES["digiface"]
        self.assertFalse(digi.supports_width)
        self.assertFalse(digi.supports_loopback)
        self.assertFalse(digi.supports_pre_post_meters)
        st = m.default_state(4)
        dev.upgrade_settings(st)
        cfg, cmds = dev.device_words(st)
        self.assertEqual(cfg, 0)
        self.assertIn(0x307B0000, cmds)
        self.assertIn("Class Compliant", dev.missing_hint())

    def test_damaged_settings_go_back_to_their_defaults(self):
        s = ucx2.default_settings()
        s.update(clock="bogus", clock_edited=1, opt_out="aes", spdif_pro=None)
        s["in"].update(
            gain=["x", 90.0, 40.0, 24.0, 20.0, 9.5, -5.0, 12.0],
            level=[1.5, 1, 2, -1, True, 0],
            hiz=[0, True],
            ms_proc=["yes"] + [False] * 19,
        )
        s["out"]["level"] = [2, None, 3, -1, 0, 1, 2, 1]   # AN 1-6: 0..2, PH 7/8: 0..1
        s["out"]["balance"] = [-150, 150, "bad", True] + [0] * 16
        s["out"]["loopback"] = [1] + [False] * 19
        s["out"]["mono"] = ["no"] + [False] * 19
        s["out"]["crossfeed"] = [-1, 6, 3, True, 1.5] + [0] * 15
        s = ucx2.upgrade_settings(s)
        self.assertEqual((s["clock"], s["clock_edited"], s["opt_out"], s["spdif_pro"]),
                         ("internal", False, "adat", False))
        self.assertEqual(s["in"]["gain"], [0.0, 75.0, 24.0, 24.0, 12.0, 9.5, 0.0, 12.0])
        self.assertEqual(s["in"]["level"], [0, 1, 0, 0, 0, 0])
        self.assertEqual(s["in"]["hiz"], [False, True])
        self.assertFalse(s["in"]["ms_proc"][0])
        self.assertEqual(s["out"]["level"], [2, 0, 0, 0, 0, 1, 0, 1])
        self.assertEqual(s["out"]["balance"][:4], [-100, 100, 0, 0])
        self.assertFalse(s["out"]["loopback"][0])
        self.assertFalse(s["out"]["mono"][0])
        self.assertEqual(s["out"]["crossfeed"][:5], [0, 0, 3, 0, 0])
        ucx2.usb_commands(s)                # what the damaged values used to break


if __name__ == "__main__":
    unittest.main()
