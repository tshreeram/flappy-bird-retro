"""Procedurally generated chiptune audio for the retro Flappy Bird clone.

Every sound effect and the background music loop are synthesised at runtime
with NumPy using classic chiptune channels (pulse/square lead, triangle bass,
noise percussion), so the game ships without any binary audio assets.

The :class:`AudioEngine` degrades gracefully: if the mixer or NumPy is
unavailable the game simply runs silently.
"""
from __future__ import annotations

import io
import wave
from typing import Dict, Optional

import pygame

try:
    import numpy as np
except ImportError:  # pragma: no cover - numpy is a hard requirement
    np = None  # type: ignore[assignment]

from . import constants as C

# --------------------------------------------------------------------------
# Music theory helpers
# --------------------------------------------------------------------------

_NOTE_SEMITONE = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5,
    "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11,
}


def note_freq(name: str) -> float:
    """Convert a note name such as ``"C4"`` or ``"F#3"`` to Hz (A4=440)."""
    letter = name[0]
    i, acc = 1, 0
    if len(name) > 1 and name[1] in "#b":
        acc = 1 if name[1] == "#" else -1
        i = 2
    octave = int(name[i:])
    semitone = _NOTE_SEMITONE[letter] + acc + 12 * (octave + 1)
    return 440.0 * 2.0 ** ((semitone - 69) / 12.0)


# --------------------------------------------------------------------------
# Synthesis primitives
# --------------------------------------------------------------------------

def _t(dur: float) -> "np.ndarray":
    """Time vector of length ``dur`` seconds."""
    return np.arange(int(dur * C.SAMPLE_RATE)) / C.SAMPLE_RATE


def _phase(freq: float, dur: float) -> "np.ndarray":
    return 2.0 * np.pi * freq * _t(dur)


def _sweep_phase(f0: float, f1: float, dur: float) -> "np.ndarray":
    """Phase of a linear pitch sweep from ``f0`` to ``f1`` Hz."""
    n = int(dur * C.SAMPLE_RATE)
    freqs = np.linspace(f0, f1, n)
    return 2.0 * np.pi * np.cumsum(freqs) / C.SAMPLE_RATE


def _osc(kind: str, phase: "np.ndarray") -> "np.ndarray":
    """Sample an oscillator: ``sine``, ``square`` (50% pulse), ``pulse25``
    (softer 25% duty) or ``triangle``."""
    s = np.sin(phase)
    if kind == "square":
        return np.sign(s) * 0.9
    if kind == "pulse25":
        # 25% duty cycle - thinner, less piercing than a 50% square wave.
        return np.where(phase % (2.0 * np.pi) < 0.5 * np.pi, 1.0, -1.0) * 0.9
    if kind == "triangle":
        return (2.0 / np.pi) * np.arcsin(s)
    return s


def _lowpass(x: "np.ndarray", cutoff_hz: float,
             sr: int) -> "np.ndarray":
    """FFT-based smooth low-pass; tames the harshness of pulse waves."""
    n = len(x)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    gain = 1.0 / (1.0 + (freqs / cutoff_hz) ** 4)
    return np.fft.irfft(spec * gain, n)


def _pluck(n: int, decay: float) -> "np.ndarray":
    """Percussive envelope: 4 ms attack followed by exponential decay."""
    env = np.exp(-np.linspace(0.0, decay, n))
    a = min(int(0.004 * C.SAMPLE_RATE), n)
    if a > 0:
        env[:a] *= np.linspace(0.0, 1.0, a)
    return env


def _to_int16(samples: "np.ndarray") -> "np.ndarray":
    return (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)


def _make_sound(samples: "np.ndarray") -> pygame.mixer.Sound:
    """Build a mixer sound, tiling to stereo if the mixer is stereo."""
    arr = _to_int16(samples)
    info = pygame.mixer.get_init()
    channels = info[2] if info else 1
    if channels == 2:
        arr = np.repeat(arr.reshape(-1, 1), 2, axis=1)
    return pygame.sndarray.make_sound(arr)


def _wav_bytes(samples: "np.ndarray") -> bytes:
    """Encode mono float samples as 16-bit PCM WAV bytes."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(C.SAMPLE_RATE)
        w.writeframes(_to_int16(samples).tobytes())
    return buf.getvalue()


# --------------------------------------------------------------------------
# Sound effects
# --------------------------------------------------------------------------

def _sfx_flap(rng: "np.Generator") -> "np.ndarray":
    """Short soft noise burst + falling pitch blip."""
    dur = 0.08
    n = int(dur * C.SAMPLE_RATE)
    noise = rng.standard_normal(n) * _pluck(n, 20.0) * 0.5
    tone = _osc("sine", _sweep_phase(560.0, 240.0, dur)) * _pluck(n, 26.0) * 0.45
    return noise + tone


def _sfx_score(rng: "np.Generator") -> "np.ndarray":
    """Classic retro 'coin' double blip (B5 -> E6 square wave)."""
    out = np.zeros(int(0.24 * C.SAMPLE_RATE))
    for i, (freq, dur) in enumerate([(987.77, 0.07), (1318.51, 0.15)]):
        n = int(dur * C.SAMPLE_RATE)
        seg = _osc("square", _phase(freq, dur)) * _pluck(n, 9.0) * 0.55
        s = int(i * 0.08 * C.SAMPLE_RATE)
        e = min(s + n, len(out))
        out[s:e] += seg[: e - s]
    return out


def _sfx_hit(rng: "np.Generator") -> "np.ndarray":
    """Death crash: soft descending triangle thud + quiet noise burst.

    Deliberately low-amplitude - this fires on every death and a harsh
    square-wave blast was fatiguing during long sessions.
    """
    dur = 0.3
    n = int(dur * C.SAMPLE_RATE)
    thud = _osc("triangle", _sweep_phase(220.0, 55.0, dur)) * _pluck(n, 7.0) * 0.55
    out = np.zeros(n)
    out[:n] += thud
    hn = int(0.12 * C.SAMPLE_RATE)
    crash = rng.standard_normal(hn) * _pluck(hn, 30.0) * 0.28
    out[:hn] += crash
    return out


def _sfx_coin(rng: "np.Generator") -> "np.ndarray":
    """Bright pickup chime: three-note rising arpeggio (C6 E6 G6)."""
    out = np.zeros(int(0.3 * C.SAMPLE_RATE))
    for i, freq in enumerate((1046.5, 1318.51, 1567.98)):
        n = int(0.09 * C.SAMPLE_RATE)
        seg = _osc("pulse25", _phase(freq, 0.09)) * _pluck(n, 10.0) * 0.5
        s = int(i * 0.07 * C.SAMPLE_RATE)
        e = min(s + n, len(out))
        out[s:e] += seg[: e - s]
    return out


def _sfx_powerup(rng: "np.Generator") -> "np.ndarray":
    """Power-up pickup: brighter four-note rising run (C6 E6 G6 C7)."""
    out = np.zeros(int(0.36 * C.SAMPLE_RATE))
    for i, freq in enumerate((1046.5, 1318.51, 1567.98, 2093.0)):
        n = int(0.09 * C.SAMPLE_RATE)
        seg = _osc("pulse25", _phase(freq, 0.09)) * _pluck(n, 8.0) * 0.5
        s = int(i * 0.07 * C.SAMPLE_RATE)
        e = min(s + n, len(out))
        out[s:e] += seg[: e - s]
    return out


def _sfx_blip(rng: "np.Generator") -> "np.ndarray":
    """Soft dry UI blip for menu switches (mode and skin cycles).

    One short tone with a fast exponential decay - no noise, no sweep,
    no wobble.  Replaces the white-noise swoosh that felt clanky when
    flipping through menu options.
    """
    dur = 0.08
    n = int(dur * C.SAMPLE_RATE)
    return _osc("sine", _phase(784.0, dur)) * _pluck(n, 14.0) * 0.24


def _sfx_gameover(rng: "np.Generator") -> "np.ndarray":
    """Gentle two-note descent played when the game-over panel appears.

    Warm low sine notes (E4 -> B3), quiet and softly decaying - it fires
    right after the death crash and must not compete with it.
    """
    out = np.zeros(int(0.42 * C.SAMPLE_RATE))
    for i, freq in enumerate((329.63, 246.94)):
        n = int(0.18 * C.SAMPLE_RATE)
        seg = _osc("sine", _phase(freq, 0.18)) * _pluck(n, 12.0) * 0.16
        s = int(i * 0.24 * C.SAMPLE_RATE)
        e = min(s + n, len(out))
        out[s:e] += seg[: e - s]
    return out


# --------------------------------------------------------------------------
# Background music
# --------------------------------------------------------------------------

def _build_music(rng: "np.Generator") -> bytes:
    """Compose and render a seamless looping chiptune track.

    Structure: 8 bars in C major (I - V - vi - IV x2) at :data:`constants.BPM`.
    Channels: mellow same-octave pulse lead on quarter notes (rests on the
    off-beats), steady triangle bass, quiet noise hats.  The whole mix is
    low-passed to stay gentle on the ears.
    The loop length is an exact multiple of the bar length, so ``play(-1)``
    loops without a click or gap.
    """
    sr = C.SAMPLE_RATE
    eighth = 60.0 / C.BPM / 2.0  # duration of one eighth note (seconds)

    chords = [
        ["C4", "E4", "G4"],
        ["G3", "B3", "D4"],
        ["A3", "C4", "E4"],
        ["F3", "A3", "C4"],
    ] * 2

    # Two alternating arpeggio patterns keep the melody interesting.
    patterns = [
        [1, 2, 0, 2, 1, 2, 0, 2],
        [2, 1, 2, 0, 2, 1, 0, 1],
    ]

    total = len(chords) * 8 * eighth
    mix = np.zeros(int(total * sr))

    def add(sig: "np.ndarray", t0: float) -> None:
        s = int(t0 * sr)
        e = min(s + len(sig), len(mix))
        if s < len(mix):
            mix[s:e] += sig[: e - s]

    for bar, chord in enumerate(chords):
        for k in range(8):
            t0 = (bar * 8 + k) * eighth

            # Lead: chord tone in its written octave, soft pulse, quick
            # decay, quarter-note density - the off-beats are rests.
            if k % 2 == 0:
                lead_f = note_freq(chord[patterns[bar % 2][k]])
                lead_n = int(eighth * 1.2 * sr)
                lead = _osc("pulse25", _phase(lead_f, eighth * 1.2)) \
                    * _pluck(lead_n, 8.0) * 0.20
                add(lead, t0)

            # Bass: root on the downbeat of each pair of beats, triangle.
            if k % 4 == 0:
                bass_f = note_freq(chord[0]) / 2.0
                bass_n = int(eighth * 2.0 * sr)
                bass = _osc("triangle", _phase(bass_f, eighth * 2.0)) \
                    * _pluck(bass_n, 6.0) * 0.13
                add(bass, t0)

            # Percussion: quiet noise hats on the off-beats only.
            if k % 2:
                hn = int(0.03 * sr)
                hat = rng.standard_normal(hn) * _pluck(hn, 34.0) * 0.05
                add(hat, t0)

    mix = _lowpass(mix, 3200.0, sr)       # soften the pulse-wave edge
    mix = np.tanh(mix * 1.15) * 0.75      # gentle soft-clip
    return _wav_bytes(mix)


def _build_menu_music() -> bytes:
    """Compose and render the calm menu theme.

    Four bars of Am - F - C - G at :data:`constants.BPM_MENU`: a sparse
    whole-note triangle lead (chord fifths), a soft half-note bass and no
    percussion - the menu loop stays slower and quieter than gameplay.
    The loop length is an exact multiple of the bar length.
    """
    sr = C.SAMPLE_RATE
    eighth = 60.0 / C.BPM_MENU / 2.0

    melody = ["E5", "C5", "G4", "B4"]     # chord fifths, one per bar
    roots = ["A3", "F3", "C4", "G3"]

    total = len(melody) * 8 * eighth
    mix = np.zeros(int(total * sr))

    def add(sig: "np.ndarray", t0: float) -> None:
        s = int(t0 * sr)
        e = min(s + len(sig), len(mix))
        if s < len(mix):
            mix[s:e] += sig[: e - s]

    for bar in range(len(melody)):
        t0 = bar * 8 * eighth
        lead_n = int(eighth * 3.6 * sr)
        lead = _osc("triangle", _phase(note_freq(melody[bar]), eighth * 3.6)) \
            * _pluck(lead_n, 3.0) * 0.14
        add(lead, t0)
        for k in (0, 4):
            bass_n = int(eighth * 3.6 * sr)
            bass = _osc("triangle",
                        _phase(note_freq(roots[bar]) / 2.0, eighth * 3.6)) \
                * _pluck(bass_n, 4.0) * 0.11
            add(bass, t0 + k * 4 * eighth)
        stab_n = int(eighth * 1.4 * sr)
        stab = _osc("pulse25", _phase(note_freq(roots[bar]), eighth * 1.4)) \
            * _pluck(stab_n, 9.0) * 0.05
        add(stab, t0 + 4 * eighth)

    mix = _lowpass(mix, 2400.0, sr)
    mix = np.tanh(mix * 1.15) * 0.75
    return _wav_bytes(mix)


def _build_intensity_layer(rng: "np.Generator") -> "np.ndarray":
    """Render the percussive intensity bed for high scores.

    Same tempo and loop length as :func:`_build_music` (8 bars at
    :data:`constants.BPM`), so the layer can be started and stopped
    mid-run over the calm track without a phase jump: 16th-note noise
    hats, quarter-note triangle kicks and an eighth-note
    A-minor-pentatonic arpeggio that sits inside every chord of the
    gameplay progression.
    """
    sr = C.SAMPLE_RATE
    eighth = 60.0 / C.BPM / 2.0
    sixteenth = eighth / 2.0

    total = 8 * 8 * eighth
    mix = np.zeros(int(total * sr))

    def add(sig: "np.ndarray", t0: float) -> None:
        s = int(t0 * sr)
        e = min(s + len(sig), len(mix))
        if s < len(mix):
            mix[s:e] += sig[: e - s]

    arp = [440.00, 523.25, 587.33, 659.25, 783.99]  # A4 C5 D5 E5 G5
    for i in range(8 * 8):
        t0 = i * eighth
        for j in range(2):
            hn = int(sixteenth * 0.9 * sr)
            hat = rng.standard_normal(hn) \
                * _pluck(hn, 30.0) * (0.09 if j == 0 else 0.15)
            add(hat, t0 + j * sixteenth)
        if i % 2 == 0:
            kn = int(0.09 * sr)
            kick = _osc("triangle", _sweep_phase(130.0, 45.0, 0.09)) \
                * _pluck(kn, 22.0) * 0.38
            add(kick, t0)
        an = int(eighth * 0.9 * sr)
        arp_note = _osc("pulse25", _phase(arp[i % len(arp)], eighth * 0.9)) \
            * _pluck(an, 11.0) * 0.125
        add(arp_note, t0)

    return _lowpass(mix, 3600.0, sr)


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------

class AudioEngine:
    """Owns all sound effects and the music loop.

    All public methods are safe to call even when audio is unavailable -
    they simply become no-ops - which keeps the game loop free of checks.
    """

    def __init__(self) -> None:
        self.available = False
        self.muted = False
        self.volume = 1.0
        self._sfx: Dict[str, pygame.mixer.Sound] = {}
        self._music_data: Optional[bytes] = None
        self._menu_data: Optional[bytes] = None
        self._intensity_data: Optional[bytes] = None
        self._intensity_sound: Optional[pygame.mixer.Sound] = None
        self._track: Optional[str] = None    # "menu" / "game" / None
        self._intense = False

        try:
            pygame.mixer.pre_init(C.SAMPLE_RATE, -16, 1, 512)
            pygame.mixer.init()
        except pygame.error:
            return
        if np is None:
            return

        try:
            rng = np.random.default_rng(1234)  # deterministic asset seed
            builders = {
                "flap": _sfx_flap,
                "score": _sfx_score,
                "hit": _sfx_hit,
                "blip": _sfx_blip,
                "gameover": _sfx_gameover,
                "coin": _sfx_coin,
                "powerup": _sfx_powerup,
            }
            for name, build in builders.items():
                self._sfx[name] = _make_sound(build(rng))
            # Built in this order so the calm track keeps its exact rng
            # stream (its rms/crest pins decode these bytes).
            self._music_data = _build_music(rng)
            self._menu_data = _build_menu_music()
            layer = _build_intensity_layer(rng)
            self._intensity_data = _wav_bytes(layer)
            self._intensity_sound = _make_sound(layer)
            self.available = True
            self._apply_volume()
        except Exception as exc:  # pragma: no cover - environment dependent
            print(f"[audio] disabled: {exc}")
            self._sfx.clear()
            self.available = False

    # -- internal ----------------------------------------------------------

    def _apply_volume(self) -> None:
        factor = (0.0 if self.muted else 1.0) * self.volume
        for sound in self._sfx.values():
            sound.set_volume(C.SFX_VOLUME * factor)
        if self._intensity_sound is not None:
            # The intensity bed is music, not an SFX: same music volume.
            self._intensity_sound.set_volume(C.MUSIC_VOLUME * factor)
        if self.available:
            try:
                pygame.mixer.music.set_volume(C.MUSIC_VOLUME * factor)
            except pygame.error:
                pass

    # -- public API --------------------------------------------------------

    def play(self, name: str) -> None:
        """Play a named sound effect (no-op when muted or unavailable)."""
        if self.available and not self.muted:
            sound = self._sfx.get(name)
            if sound is not None:
                sound.play()

    def play_flap(self) -> None:
        self.play("flap")

    def play_score(self) -> None:
        self.play("score")

    def play_hit(self) -> None:
        self.play("hit")

    def play_blip(self) -> None:
        self.play("blip")

    def play_gameover(self) -> None:
        self.play("gameover")

    def play_coin(self) -> None:
        self.play("coin")

    def play_powerup(self) -> None:
        self.play("powerup")

    def start_music(self) -> None:
        """Start the calm gameplay loop from the top (infinite, seamless)."""
        if not self.available or self._music_data is None:
            return
        try:
            pygame.mixer.music.load(io.BytesIO(self._music_data))
            pygame.mixer.music.play(-1)
            self._track = "game"
            self._stop_intensity()
            self._apply_volume()
        except pygame.error as exc:  # pragma: no cover
            print(f"[audio] music unavailable: {exc}")

    def play_menu_music(self) -> None:
        """Start the calm menu theme; a no-op when it already plays."""
        if not self.available or self._menu_data is None:
            return
        if self._track == "menu":
            return
        try:
            pygame.mixer.music.load(io.BytesIO(self._menu_data))
            pygame.mixer.music.play(-1)
            self._track = "menu"
            self._stop_intensity()
            self._apply_volume()
        except pygame.error as exc:  # pragma: no cover
            print(f"[audio] menu music unavailable: {exc}")

    def set_intensity(self, on: bool) -> None:
        """Layer the percussive bed over the calm track (idempotent).

        The layer sound loops on a mixer channel of its own choosing, so
        the base track keeps playing seamlessly while the bed starts and
        stops mid-run.  ``Sound.stop()`` only stops instances of this
        Sound, so it can never cut an SFX short.
        """
        on = bool(on)
        if on == self._intense:
            return
        self._intense = on
        if not self.available or self._intensity_sound is None:
            return
        try:
            if on:
                self._intensity_sound.play(loops=-1)
            else:
                self._intensity_sound.stop()
        except pygame.error:
            pass

    def _stop_intensity(self) -> None:
        """Force the intensity layer off; track switches reset it."""
        self._intense = False
        if self._intensity_sound is not None:
            try:
                self._intensity_sound.stop()
            except pygame.error:
                pass

    def stop_music(self) -> None:
        self._track = None
        self._stop_intensity()
        if not self.available:
            return
        try:
            pygame.mixer.music.stop()
        except pygame.error:
            pass

    def set_volume(self, value: float) -> None:
        """Set the master volume (0.0-1.0); composes with mute."""
        self.volume = min(1.0, max(0.0, float(value)))
        self._apply_volume()

    def toggle_mute(self) -> bool:
        """Flip the mute state; returns the new muted flag."""
        self.muted = not self.muted
        self._apply_volume()
        return self.muted