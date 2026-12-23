# Added context

- Production needs WebP and AVIF input, EXIF orientation handling, and five output sizes per upload.
- The 2024 benchmark measured JPEG-only resizing on a desktop machine; it did not include startup time, memory use, or WebP/AVIF support.
- sharp is MIT licensed, has prebuilt binaries for our Linux x64 runtime, and already handles all required formats and EXIF orientation.
- The in-house prototype never handled WebP or AVIF; adding them is estimated at four engineer-weeks plus ongoing decoder maintenance.
- We have not measured sharp's latency with our real upload mix on production hardware.
