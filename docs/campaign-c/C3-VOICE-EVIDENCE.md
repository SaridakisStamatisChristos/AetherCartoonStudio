# C3 measured local voice evidence

Exact source d3e2116beedb406f5a958c862bfd1e66db2b2949. [Voice job](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47279632928), [artifact](https://github.com/SaridakisStamatisChristos/AetherCartoonStudio/actions/runs/47279632928/artifacts/15814299047). Downloaded c3-voice.json SHA-256 32812c77679c81fd6e47f0d7f06475f60593b2b556f825d570b80b785f248d4f. Independently recalculated all three canonical receipt digests from JSON, all matched. Nine fresh CPU clips, zero films. Sample counts and timings are observed, not synthesized here; underlying WAV bytes were not included in the artifact, so their recorded hashes cannot be independently rehashed from this artifact.

| Voice | Language | Speed | Words | Seconds | Evidence SHA-256 |
| --- | --- | --- | --- | --- | --- |
| af_heart | en-us | 1 | 29 | 9.452625 | bec3b4a304b99a22584f6bbdd0282f0107d35a63af2a199636fff7df354ed248 |
| am_puck | en-us | 1 | 29 | 9.078625 | 817dd8caf7ba6c3753ccbc5998543215174723957c242b38eedd1bddf97a8758 |
| bm_george | en-gb | 1 | 29 | 11.155208333333334 | 9163e12a08c565440ebd436a648ed66b0700b7615ae3f601154fd7f89a5bbaa2 |

Runtime: kokoro-onnx 0.6.1, onnxruntime 1.32.0, phonemizer 3.6.0, espeakng-loader 0.2.4, CPUExecutionProvider. Model beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a; voices bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d. These are narrow calibration observations; actual final speech duration requires synthesis and C7/C8 reconciliation.
