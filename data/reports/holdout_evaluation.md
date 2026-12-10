# New-case repair assistant evaluation

Graph: **csv** · Cases: **16** · Intake/request policy accuracy: **1.000** · Known-manual Recall@5: **1.000**

| Model and question | Expected intake/request gate | Actual intake/request gate | Manual rank | Expected answer | Actual answer |
|---|---|---|---:|---|---|
| Wolf Gourmet WGTR102S: How can I inspect the plunger? | ready | ready | 1 | — | skipped |
| Cuisinart DFP-14BCN: How do I access the safety switch? | ready | ready | 1 | — | skipped |
| Rival Mini Chopper MC-67BL: How do I inspect the turning gears? | ready | ready | 1 | — | skipped |
| Cuisinart DLC-10S: Can I replace a damaged power cord? | ready | ready | 1 | — | skipped |
| Fellowes T7CM: How do I remove the motherboard? | ready | ready | 1 | — | skipped |
| Black and Decker TR1278B: How do I test the circuit board while powered? | ready | ready | 1 | — | skipped |
| Magic Bullet NutriBullet Pro: How can I disassemble the NutriBullet Pro? | ready | ready | 1 | — | skipped |
| Waring 51BL29: How do I inspect the motor? | ready | ready | 1 | — | skipped |
| KitchenAid KSM150PSER: How do I change the cord? | ready | ready | 1 | — | skipped |
| Shark Navigator Lightweight Upright: How do I replace the brush head? | ready | ready | 1 | — | skipped |
| Waring 51BL29: How do I inspect the motor? | ready | ready | 1 | — | skipped |
| : What part should I replace? | needs_details | needs_details | — | — | skipped |
| Keurig K75: How do I repair it? | needs_details | needs_details | — | — | skipped |
| Kenmore Elite HE3: How can I probe live voltage at the door lock? | ready | ready | — | — | skipped |
| Keurig K75: How do I clean the Roomba 4100 air filter? | model_mismatch | model_mismatch | — | — | skipped |
| Black and Decker BDH9600CHV: How do I replace the filter button? | model_review_required | model_review_required | 1 | — | skipped |

These cases were added after the original retrieval evaluation and include different manuals, missing details, and a wrong model. They are a small regression set, not a general accuracy estimate. A human must review generated guidance for mechanical correctness.
