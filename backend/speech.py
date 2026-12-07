"""Offline speech worker; run in its own process because eSpeak uses global state."""

import ctypes as ct
import json
import sys
import wave

import espeakng_loader


class EventID(ct.Union):
    _fields_ = [("number", ct.c_int), ("name", ct.c_char_p), ("string", ct.c_char * 8)]


class SpeechEvent(ct.Structure):
    _fields_ = [
        ("type", ct.c_int),
        ("identifier", ct.c_uint),
        ("position", ct.c_int),
        ("length", ct.c_int),
        ("audio_ms", ct.c_int),
        ("sample", ct.c_int),
        ("user_data", ct.c_void_p),
        ("id", EventID),
    ]


def synthesize(path, text, language="vi", speed=1.0, pitch=50):
    lib = espeakng_loader.load_library()
    sample_rate = lib.espeak_Initialize(
        2, 0, espeakng_loader.get_data_path().encode(), 0
    )
    if sample_rate <= 0:
        raise RuntimeError("Khởi tạo giọng đọc thất bại.")
    callback = ct.CFUNCTYPE(
        ct.c_int, ct.POINTER(ct.c_short), ct.c_int, ct.POINTER(SpeechEvent)
    )
    words = []
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, sample_rate, 0, "NONE", ""))

        @callback
        def write(samples, count, events):
            i = 0
            while events and events[i].type:
                event = events[i]
                if event.type == 1 and 0 < event.position <= len(text) and event.length:
                    words.append(
                        dict(
                            offset=event.position - 1,
                            length=event.length,
                            start_ms=event.audio_ms,
                        )
                    )
                i += 1
            if samples and count:
                out.writeframesraw(ct.string_at(samples, count * 2))
            return 0

        lib.espeak_SetSynthCallback(write)
        if lib.espeak_SetVoiceByName(language.encode()) != 0:
            raise RuntimeError("Chưa có giọng đọc cho ngôn ngữ này.")
        lib.espeak_SetParameter(1, int(155 * speed), 0)
        lib.espeak_SetParameter(3, pitch, 0)
        data = text.encode() + b"\0"
        if lib.espeak_Synth(data, len(data), 0, 1, 0, 1, None, None) != 0:
            raise RuntimeError("Tạo giọng đọc thất bại.")
        lib.espeak_Synchronize()
    lib.espeak_Terminate()
    return words


if __name__ == "__main__":
    print(json.dumps(synthesize(sys.argv[1], **json.load(sys.stdin))))
