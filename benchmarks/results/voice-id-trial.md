# Voice ID trial calibration on simulated microphones

28 December 2026. This checks the [trial](../../docs/voice-id.md) against
the research clips available during development. The personal trial is still pending.

The sample contains 40 LibriSpeech readers and four evaluation clips per reader
on each simulated input. For the 29 readers with separate recording sessions,
enrollment used three other clips on each of three simulated devices (headset,
laptop A and phone MEMS). Each device contributes a unit vector to a single
normalized average. Evaluation uses the laptop and phone simulations. The TV
mixes add measured VOiCES background audio. A person appears in many comparisons,
so these counts are correlated.

The trial removes pauses from 16 kHz PCM in 20 ms windows. Keeping up to 100 ms
of quieter sound around loud frames preserved consonants missed with only 20 ms
of context. On the simulated phone, one-second owner matches at the follow-up
threshold rose from 90/116 to 101/116. Other speakers' matches also rose, from
250/4,524 to 300/4,524.

## Results by duration

One-second clips with the 0.30 cutoff simulate a recent clear match. An isolated
request uses 0.40. The higher risk on short follow-ups is one reason to keep the
window short and require a click on confirmation cards.

| Input | Owner accepted after a clear match | Other accepted after a clear match | Owner accepted in isolation | Other accepted in isolation |
| --- | ---: | ---: | ---: | ---: |
| Laptop | 94.8% | 8.0% | 87.9% | 1.0% |
| Phone | 87.1% | 6.6% | 76.7% | 0.9% |

For longer requests, the table includes only clips with at least 1.5 s left
after removing pauses. A score of 0.40 passes. The TV level is relative to speech.

| Clip | Input | Owner accepted | Other accepted |
| --- | --- | ---: | ---: |
| 2 s quiet | Laptop | 110/112 (98.2%) | 88/4,383 (2.0%) |
| 2 s quiet | Phone | 105/107 (98.1%) | 84/4,069 (2.1%) |
| 2 s TV −10 dB | Laptop | 81/84 (96.4%) | 59/3,251 (1.8%) |
| 2 s TV −10 dB | Phone | 83/90 (92.2%) | 59/3,390 (1.7%) |
| 2 s TV −3 dB | Laptop | 93/103 (90.3%) | 77/3,957 (1.9%) |
| 2 s TV −3 dB | Phone | 77/103 (74.8%) | 59/3,957 (1.5%) |
| 4 s quiet | Laptop | 116/116 (100%) | 143/4,524 (3.16%) |
| 4 s quiet | Phone | 116/116 (100%) | 135/4,524 (2.98%) |

## Cutoff choice

Keep 0.40 for the personal trial. Lowering it to 0.38 raised owner acceptance
on the simulated phone with TV at −10 dB to 85/90 (94.4%), still below 95%.
Other speakers' acceptance rose to 96/3,390 (2.83%). At 0.37 the owner count
stayed the same and other speakers exceeded 3%. Going the other way, 0.42 would
bring four-second laptop false accepts down to 2.43% but cut phone recognition
with TV at −10 dB to 90%. No single cutoff tested met both goals in all these
conditions. Use results from real microphones before deciding on a change.

Single-thread ONNX inference on this Mac took a median 37 ms for one-second
clips, 69 ms for two seconds in quiet and 141 ms for four seconds. The respective
95th percentiles were 40, 77 and 152 ms. These measurements exclude model load,
speech detection and the recognition of words. They do not measure the delay
a user experiences.
