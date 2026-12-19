"""
sound_manager.py — จัดการเสียงเอฟเฟกต์ (นับถอยหลัง 3 วิสุดท้าย & ชัตเตอร์)
==========================================================================
- โหลดไฟล์ assets/sounds/countdown_beep.wav และ assets/sounds/shutter.wav ผ่าน get_resource_path()
- หากไม่มีไฟล์ .wav ให้สังเคราะห์ไฟล์ WAV Fallback อัตโนมัติลง .NUMediaBooth_Temp/sounds/
- ใช้ QSoundEffect เล่นเสียงแบบไม่บล็อก UI Thread และครอบ try-except เผื่อเครื่องไม่มีอุปกรณ์เสียง
"""

from __future__ import annotations

import logging
import math
import os
import struct
import wave

from PyQt6.QtCore import QObject, QUrl
from PyQt6.QtMultimedia import QSoundEffect

from path_manager import get_dynamic_path, get_resource_path

logger = logging.getLogger(__name__)


def generate_countdown_beep_wav(
    filepath: str,
    freq_hz: float = 880.0,
    duration_ms: int = 120,
    sample_rate: int = 44100,
    amplitude: float = 0.45,
) -> str:
    """สร้างไฟล์ WAV โทน sine beep นุ่มๆ (~880Hz, 120ms) พร้อม fade-in/out"""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    num_samples = max(1, int(sample_rate * (duration_ms / 1000.0)))
    fade_in_samples = max(1, int(sample_rate * 0.010))   # 10ms fade-in
    fade_out_samples = max(1, int(sample_rate * 0.025))  # 25ms fade-out

    frames = bytearray()
    for i in range(num_samples):
        t = i / float(sample_rate)
        # โทนหลัก 880Hz + ฮาร์มอนิกอ่อนๆ เพื่อความนุ่มนวล
        sample = math.sin(2.0 * math.pi * freq_hz * t) * 0.85
        sample += math.sin(2.0 * math.pi * (freq_hz * 2.0) * t) * 0.15

        # Envelope fade-in / fade-out ป้องกันเสียงคลิกแตก
        env = 1.0
        if i < fade_in_samples:
            env = i / float(fade_in_samples)
        elif i >= num_samples - fade_out_samples:
            env = max(0.0, (num_samples - 1 - i) / float(fade_out_samples))

        val = int(max(-32767, min(32767, sample * env * amplitude * 32767)))
        frames.extend(struct.pack("<h", val))

    with wave.open(filepath, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    return filepath


def generate_shutter_wav(
    filepath: str,
    duration_ms: int = 90,
    sample_rate: int = 44100,
    amplitude: float = 0.65,
) -> str:
    """สร้างไฟล์ WAV เสียงชัตเตอร์คลิกสั้นๆ (~90ms) แบบ deterministic ไม่ใช้ random"""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    num_samples = max(1, int(sample_rate * (duration_ms / 1000.0)))
    second_click_idx = int(sample_rate * 0.032)  # ม่านชัตเตอร์ปิดรอบสองที่ 32ms

    frames = bytearray()
    # Deterministic LCG สำหรับเนื้อเสียงชัตเตอร์คลิกแบบ mechanical
    state = 0x12345678
    for i in range(num_samples):
        t = i / float(sample_rate)
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        noise = (state / float(0x7FFFFFFF)) * 2.0 - 1.0

        # Transient แรก (ม่านชัตเตอร์เปิด)
        env1 = math.exp(-t * 110.0)
        tone1 = math.sin(2.0 * math.pi * 1650.0 * t) * 0.35 + noise * 0.65
        sig = tone1 * env1

        # Transient ที่สอง (ม่านชัตเตอร์ปิด)
        if i >= second_click_idx:
            t2 = (i - second_click_idx) / float(sample_rate)
            env2 = math.exp(-t2 * 130.0)
            tone2 = math.sin(2.0 * math.pi * 1200.0 * t2) * 0.30 + noise * 0.50
            sig += tone2 * env2 * 0.8

        # Fade-out ท้ายไฟล์ 5ms
        tail = int(sample_rate * 0.005)
        if i >= num_samples - tail:
            sig *= max(0.0, (num_samples - 1 - i) / float(max(1, tail)))

        val = int(max(-32767, min(32767, sig * amplitude * 32767)))
        frames.extend(struct.pack("<h", val))

    with wave.open(filepath, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    return filepath


class SoundManager(QObject):
    """ตัวจัดการเล่นเสียงเอฟเฟกต์นับถอยหลังและชัตเตอร์"""

    def __init__(self, parent: QObject | None = None, fallback_dir: str | None = None) -> None:
        super().__init__(parent)
        self.enabled: bool = True
        self.countdown_enabled: bool = True
        self.shutter_enabled: bool = True
        self.volume: int = 80

        self._fallback_dir = fallback_dir or get_dynamic_path(
            os.path.join(".NUMediaBooth_Temp", "sounds")
        )
        self.countdown_wav_path: str = ""
        self.shutter_wav_path: str = ""

        self._countdown_effect: QSoundEffect | None = None
        self._shutter_effect: QSoundEffect | None = None

        self._ensure_sound_files()
        self._init_effects()

    def _ensure_sound_files(self) -> None:
        """หาไฟล์เสียงจาก assets/sounds/ หากไม่พบให้สร้างไฟล์ WAV Fallback อัตโนมัติ"""
        res_countdown = get_resource_path(os.path.join("assets", "sounds", "countdown_beep.wav"))
        res_shutter = get_resource_path(os.path.join("assets", "sounds", "shutter.wav"))

        if os.path.isfile(res_countdown):
            self.countdown_wav_path = res_countdown
        else:
            fallback_countdown = os.path.join(self._fallback_dir, "countdown_beep.wav")
            try:
                if not os.path.isfile(fallback_countdown) or os.path.getsize(fallback_countdown) == 0:
                    generate_countdown_beep_wav(fallback_countdown)
                self.countdown_wav_path = fallback_countdown
            except Exception as e:
                logger.warning("สร้างไฟล์เสียง countdown fallback ไม่สำเร็จ: %s", e)

        if os.path.isfile(res_shutter):
            self.shutter_wav_path = res_shutter
        else:
            fallback_shutter = os.path.join(self._fallback_dir, "shutter.wav")
            try:
                if not os.path.isfile(fallback_shutter) or os.path.getsize(fallback_shutter) == 0:
                    generate_shutter_wav(fallback_shutter)
                self.shutter_wav_path = fallback_shutter
            except Exception as e:
                logger.warning("สร้างไฟล์เสียง shutter fallback ไม่สำเร็จ: %s", e)

    def _init_effects(self) -> None:
        """สร้าง QSoundEffect สำหรับไฟล์เสียงทั้ง 2 ตัวอย่างปลอดภัย"""
        try:
            if self.countdown_wav_path and os.path.isfile(self.countdown_wav_path):
                self._countdown_effect = QSoundEffect(self)
                self._countdown_effect.setSource(QUrl.fromLocalFile(self.countdown_wav_path))
                self._countdown_effect.setVolume(self.volume / 100.0)
        except Exception as e:
            logger.warning("เริ่มต้น QSoundEffect (countdown) ไม่ได้: %s", e)
            self._countdown_effect = None

        try:
            if self.shutter_wav_path and os.path.isfile(self.shutter_wav_path):
                self._shutter_effect = QSoundEffect(self)
                self._shutter_effect.setSource(QUrl.fromLocalFile(self.shutter_wav_path))
                self._shutter_effect.setVolume(self.volume / 100.0)
        except Exception as e:
            logger.warning("เริ่มต้น QSoundEffect (shutter) ไม่ได้: %s", e)
            self._shutter_effect = None

    def configure(
        self,
        enabled: bool = True,
        countdown_enabled: bool = True,
        shutter_enabled: bool = True,
        volume_0_100: int = 80,
    ) -> None:
        """อัปเดตสถานะเปิด/ปิดและระดับความดังเสียง (0-100)"""
        self.enabled = bool(enabled)
        self.countdown_enabled = bool(countdown_enabled)
        self.shutter_enabled = bool(shutter_enabled)
        self.volume = max(0, min(100, int(volume_0_100)))

        vol_float = self.volume / 100.0
        for eff in (self._countdown_effect, self._shutter_effect):
            if eff is not None:
                try:
                    eff.setVolume(vol_float)
                except Exception as e:
                    logger.debug("ตั้งค่า volume ของ QSoundEffect ไม่ได้: %s", e)

    def play_countdown_beep(self) -> bool:
        """เล่นเสียงนับถอยหลัง (คืน True หากสั่งเล่นสำเร็จ)"""
        if not self.enabled or not self.countdown_enabled or self.volume <= 0:
            return False
        if self._countdown_effect is None:
            return False
        try:
            if self._countdown_effect.isPlaying():
                self._countdown_effect.stop()
            self._countdown_effect.play()
            return True
        except Exception as e:
            logger.debug("เล่นเสียง countdown ไม่ได้: %s", e)
            return False

    def play_shutter(self) -> bool:
        """เล่นเสียงชัตเตอร์ (คืน True หากสั่งเล่นสำเร็จ)"""
        if not self.enabled or not self.shutter_enabled or self.volume <= 0:
            return False
        if self._shutter_effect is None:
            return False
        try:
            if self._shutter_effect.isPlaying():
                self._shutter_effect.stop()
            self._shutter_effect.play()
            return True
        except Exception as e:
            logger.debug("เล่นเสียง shutter ไม่ได้: %s", e)
            return False
