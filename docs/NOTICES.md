# Dependencies, licenses and data

All runtime downloads use HTTPS. [downloads.json](../downloads.json) is the machine-readable manifest. Each array contains the exact URL, expected byte count and lowercase SHA-256 digest. The launcher compares both size and digest before extracting or accepting a file. This verifies agreement with the pinned build. It does not replace publisher trust or platform security policy.

## Downloaded into .runtime

| Dependency | Version and provenance | Size in bytes | Terms |
|---|---|---:|---|
| [CPython](https://www.python.org/ftp/python/3.14.6/) | 3.14.6 embedded Windows x64 | 12,570,832 | [Python license](https://docs.python.org/3/license.html), also LICENSE.txt inside the downloaded distribution |
| [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13264) | b13264 Windows CPU x64 | 27,232,410 | [MIT](../data/llama-license.txt). The downloaded distribution also includes LICENSE-LLVM-OpenMP. |
| [Qwen2.5-0.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) | Q4_K_M at 9217f5db79a29953eb74d5343926648285ec7e67 | 491,400,032 | [Model card](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF), Apache 2.0 |

Total 531,203,274 bytes. Runtime archives are retained for later verification. The release omits the Python and native inference distributions and weights.

## Bundled components

- **Airport reference.** [airportsdata](https://github.com/mborsetti/airportsdata/tree/2ebe87f9f98f76f6edb084ea51283b85f1b5fe0f) by Mike Borsetti, with data from mwgg/Airports. [MIT license](../data/airports-license.txt). Source CSV SHA-256 `023864ede0b7242459020303cda77631c5f6132b39925cede1915d0cf05b97c4`. A filtered CSV keeps domestic rows and only fields used by the app.
- **Time zones.** [tzdata 2026.2](https://pypi.org/project/tzdata/2026.2/) wheel SHA-256 `bbe9af844f658da81a5f95019480da3a89415801f6cc966806612cc7169bffe7`. Only needed compiled zone records are included in data/zones.zip. [License notice](../data/tz-LICENSE.txt) and [Apache 2.0 text](../data/tz-LICENSE_APACHE.txt). See the [IANA time zone database](https://www.iana.org/time-zones).
- **Browser CPU inference.** [@wllama/wllama 4.1.0](https://www.npmjs.com/package/@wllama/wllama/v/4.1.0) by Xuan Son Nguyen. [MIT license](../web/vendor/LICENSE.txt) and [llama.cpp license](../data/llama-license.txt). The distribution includes the unmodified esm/index.min.js (stored as web/vendor/wllama.js) and esm/wasm/wllama.wasm. These local assets allow inference when a native binary is incompatible with Windows policy. They are served only from the local app.
- **Browser runtime integrity.** [npm archive](https://registry.npmjs.org/@wllama/wllama/-/wllama-4.1.0.tgz) SHA-512 base64 `xth8DsL5/pxqZXf48TiY7Y+kRz/mmpxe8DMwuxeid8Mbzj5NoymuLVk4NpAlHxg2R8eD3bcFJv/IIVqGlF8HxQ==`. JS SHA-256 `2ecbe275d43cfcfb853d431dc4a988bfb39252410b4d647f51db867aa7d117c7`. WASM SHA-256 `4479bbad00e1d88b434c846313ceac3e47b4fb96107e691546e78ea3d99f62f5`.
- The interface uses original vector illustrations and system font preferences. No operating-system logos, fonts or external UI libraries are distributed.

## Public data

The three live products are [NWS forecasts](https://www.weather.gov/documentation/services-web-api), [NOAA Aviation Weather Center forecasts](https://aviationweather.gov/data/api/) and [FAA airport status](https://nasstatus.faa.gov/api/airport-status-information). The screenshots and test records reflect conditions at the time of capture. No agency endorses the application. Use authoritative flight-specific information from the airline for travel decisions.
