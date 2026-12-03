"""Manifest llama.cpp dla CzatAI (D39): przypięte wydanie i sumy SHA-256 - wygenerowane z archiwum,
którego suma zgadza się z wartością `digest` w API GitHuba (ggml-org/llama.cpp, wydanie b11960).

Aktualizacja wersji = nowe wpisy tutaj (skrypt generujący: sesja Rady 2026-10-21), nigdy automatycznie.
"""
WYDANIE = "b11960"
# wydania poniżej b9059 mają znane luki w parserze GGUF (CVE-2026-43629, CVE-2026-34159)

WARIANTY = {
    "win-vulkan-x64": {
        "url": "https://github.com/ggml-org/llama.cpp/releases/download/b11960/llama-b11960-bin-win-vulkan-x64.zip",
        "sha256": "bac6914b5e83523eb008c6789eaa12669f93fbc196c3b9e8237b6672323b33e9",
        "rozmiar": 37_345_851,
        "pliki": {  # tylko to, czego potrzebuje llama-server (bez innych narzędzi i backendu RPC)
            "LICENSE-LLVM-OpenMP": "fdad1758a9e1f9d5a81e18879b3406772115edc92c24bfa36b70c654f325e8e4",
            "ggml-base.dll": "200cd9b6f0a7934c2e1c85e55289d5498332713321b03e83eb2ae3da5eeb6137",
            "ggml-cpu-alderlake.dll": "8ae4c14de9eeb5528e42cff69ed8485e6cd0e3f8601837add873a9d12199ca95",
            "ggml-cpu-cannonlake.dll": "779a9d0ede6215fba8a00fb680c1295dd62836f9d8a124437d48f9c086fc1f07",
            "ggml-cpu-cascadelake.dll": "71f6275d8aa7df86545975e02510e10280abfcc274ae419dee898746a5b2ce1b",
            "ggml-cpu-cooperlake.dll": "c0b3f9445cbd4490504c13d06e89b25bdbe9dea73784fc62c0c10ae7069de6cb",
            "ggml-cpu-haswell.dll": "0bc8209ebe520b43d8549db7d45ca87382df88c3a8b238f3dda42d96e2af178e",
            "ggml-cpu-icelake.dll": "81f86f655c82dfe330f9ee269b97a2b21352e5e876bd385d48bc61d9a6ca230b",
            "ggml-cpu-ivybridge.dll": "52f262a610ac189d0375472c66c46b7b366d618916ed67a2b119e69023c3f943",
            "ggml-cpu-piledriver.dll": "340c9dc4c5618fa4f89e6311c31f2f472d3277a87858c79b3c44890b0e92d1e7",
            "ggml-cpu-sandybridge.dll": "6251d2dc50745bad1d0f16ea95a4484ef5d8c7cb49b5a4a33af85d199c08be61",
            "ggml-cpu-sapphirerapids.dll": "cdfdc20cb7f953f87e61ab90e234c864df4e2c2615f5651bd83a4cf27fdc4e3d",
            "ggml-cpu-skylakex.dll": "da5c7c86df8409c08fb748ed5596eba65285ead7747581daa124a7fff2f65704",
            "ggml-cpu-sse42.dll": "00efeb321bb728616cde5719bab06ea575679f7ca4967367faa70fd5ca1c8ba6",
            "ggml-cpu-x64.dll": "af7233344eec5587d531b4e875ec5bf2b1aa62c2be57b657f69cca503f0db918",
            "ggml-cpu-zen4.dll": "4ebbee0eb0c5a4e9e3c3b437d7a2876ede8f1d3e00526dad33db50f39f46e831",
            "ggml-vulkan.dll": "429b5dc6931cfc51121f05a43b4fb0b7dbf49d8c2ce38c0f72f848b308c592c8",
            "ggml.dll": "d2e63157b90c0fd15f010fb2952d032d9f3296b8406b78ff0950211cc144705b",
            "libomp.dll": "a12116ba72d1d6820407cf30be23da04ce79d6bb8a71a5ee71759c5a1faa6f1c",
            "llama-common.dll": "34370fd48c31112b2ebe4e7bb234747c1a9b39325a29e61302659c525a6049d9",
            "llama-server-impl.dll": "0b329dcfdece6a43f34d0554dec5ca0cc2efe6ee23d5aabd8141c51487668564",
            "llama-server.exe": "81f65c6681d66099e5d48757aa2c050ba958dc43816e584f0bb4181eb7c910d8",
            "llama.dll": "af13ed8cb1454a80689dbd390310995b6c4b23333e096152453fe6d0fef17356",
            "mtmd.dll": "e82d563ae9dad225a3d15d0f189e046909713e26759ae9a046f89430bc845bd3",
        },
    },
    # "macos-arm64": dopisać przy wersji na Maca (Metal) - ten sam mechanizm
}
