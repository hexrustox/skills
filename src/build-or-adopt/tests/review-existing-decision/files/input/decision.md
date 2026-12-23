# Decision memo: image thumbnailing

Decision: build an in-house thumbnailer.

Rationale: a single benchmark from 2024 showed our prototype resized a 2 MB JPEG in 15 ms, faster than the sharp library. The prototype covered JPEG input at one fixed output size.

Owner: web team.

Review date: none.
