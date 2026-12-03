"""Manifest audio.cpp dla CzatAI (D55, D84): przypięte wydanie i sumy SHA-256 - wygenerowane z archiwum,
którego suma zgadza się z wartością `digest` w API GitHuba (0xShug0/audio.cpp, wydanie v0.9.4).

Aktualizacja wersji = nowe wpisy tutaj, nigdy automatycznie. v0.9.4: także rozpoznawanie mowy (Parakeet, D84).
"""
WYDANIE = "v0.9.4"

WARIANTY = {
    "win-vulkan-x64": {
        "url": "https://github.com/0xShug0/audio.cpp/releases/download/v0.9.4/audio-v0.9.4-bin-windows-x64-vulkan.zip",
        "sha256": "804f70cf47c7b8450ef37e76fc04ecee71728345061f6e749a412932dd7db7a7",
        "rozmiar": 84_083_745,
        "pliki": {  # tylko to, czego potrzebuje audiocpp_server z Chatterboxem i Parakeetem (bez CLI, narzędzi i innych modeli)
            "LICENSE": "7e125adced85b7f84c04371179d15d51fbd702cefd060a37043fe38d6eb1722e",
            "audiocpp_server.exe": "a683b8affeeb4d0bf02422968823ca4c67b05aff25fda4f7b6bbdabd92fbaf1c",
            "model_specs/chatterbox.json": "a52b85ccbc328c514d2c02692ee3a220a9a7266f8b52b3f3942abd8c3d9397fd",
            "model_specs/parakeet_tdt.json": "3a16375dd9261496d0f10d8ee5751b124b310ceb4ca1b62d5a3131630c9e60dc",
            "msvcp140.dll": "0f885b509a685d2bbfa652fed26b5fb31d88fbdab0a978c641d1c7b8aa460aa9",
            "msvcp140_1.dll": "bfad5aef4c63a669e3c140655cdfdf395b6c979b400a447bd5dcb65ed8826c3d",
            "msvcp140_2.dll": "3ea06f0ee098b4823cb79599df3780e7f23cce52c19aac31d2a0d47efe33a5e9",
            "msvcp140_atomic_wait.dll": "640b2aefced484d0368eea5bdd06addd0658a3a70a49256e560d6923b404a479",
            "msvcp140_codecvt_ids.dll": "f2069a52880ec885ee7f0511186100eb7fada0411a2b4948fafea7735b878a18",
            "vcomp140.dll": "55aba23cdcd6484fbb06f4155b8ca75adfce7a881f10afd0c49457165e677164",
            "vcruntime140.dll": "d5e4d9a3e835fa679450145d6a7d94e36573a509317111904d9b3712c30d9066",
            "vcruntime140_1.dll": "1f2d41c4aa5db0bc33ebf7b66d72943a817d7ce6cbe880502a9403823633093f",
            "vcruntime140_threads.dll": "219915cf20822f34d5e7c1fdd4e21ae7f3396881096c51036225fb8f84b47afa",
        },
    },
}
