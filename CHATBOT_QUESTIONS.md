# Customer question bank for Vendly

These 163 distinct questions use a synthetic Sri Lankan shop. The model names, prices and specifications belong to the [test catalogue](backend/tests/test_shopping_questions.py). Each row describes what the test checks. Actual recommendations depend on the store’s available products and the customer’s priorities.

For follow-ups, the customer is viewing Echo Lite and Echo Pro and has selected Echo Lite. Recommendation tests supply a simulated provider response and check which listings the model can see, which evidence the backend accepts and which item the chat selects. Outage tests run without a model. Product detail rows show a fact that the reply must include.

## Category, feature and budget searches

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 1 | what are the earbuds with anc | Echo Pro |
| 2 | ANC thiyena earbuds monawada? | Echo Pro |
| 3 | Show ANC earbuds | Echo Pro |
| 4 | Do you have earbuds with active noise cancellation? | Echo Pro |
| 5 | ANC තියෙන earbuds මොනවද? | Echo Pro |
| 6 | ANC earbuds இருக்கா? | Echo Pro |
| 7 | ANC earbuds below Rs 5000 | Echo Pro |
| 8 | earbuds with gaming mode | Echo Pro |
| 9 | Any earbuds with AAC? | Echo Pro |
| 10 | Show me earbuds with low latency | Echo Pro |
| 11 | earbuds with dual device pairing | Echo Pro |
| 12 | Bluetooth 5.3 earbuds | Echo Pro |
| 13 | earbuds with IPX5 | Echo Pro |
| 14 | Do you have USB-C earbuds? | Echo Pro |
| 15 | Which earbuds have ENC? | Echo Lite |
| 16 | ENC thiyena earbuds ewanna | Echo Lite |
| 17 | earbuds below 2000 | Echo Lite |
| 18 | earbuds with touch controls | Echo Mini |
| 19 | Show me touch control earbuds | Echo Mini |
| 20 | send me powerbanks below Rs 2000 | Pocket Go |
| 21 | powerbanks under LKR 2,000 | Pocket Go |
| 22 | power banks below Rs. 2000 | Pocket Go |
| 23 | Rs 2000 ta adu powerbanks ewanna | Pocket Go |
| 24 | 2000ට අඩු powerbanks | Pocket Go |
| 25 | 2000க்கு கீழ் powerbanks | Pocket Go |
| 26 | powerbanks under 2k | Pocket Go |
| 27 | power banks below 2,000 please | Pocket Go |
| 28 | powerbanks with LED indicators | Pocket Go |
| 29 | Powerbanks with USB-A output | Pocket Go |
| 30 | 5000mah powerbanks | Pocket Go |
| 31 | powerbanks up to Rs 2000 | Pocket Go, Pocket Plus |
| 32 | power banks within 2000 | Pocket Go, Pocket Plus |
| 33 | Powerbanks max 2,000 | Pocket Go, Pocket Plus |
| 34 | powerbanks budget is 2000 | Pocket Go, Pocket Plus |
| 35 | powerbanks Rs 2000 or less | Pocket Go, Pocket Plus |
| 36 | show me 20000mah power banks | Pocket Max |
| 37 | powerbanks with 20,000 mAh | Pocket Max |
| 38 | 22.5W powerbanks | Pocket Max |
| 39 | power banks with built in cable | Pocket Max |
| 40 | USB-C PD powerbanks | Pocket Max |
| 41 | 20k mAh powerbanks | Pocket Max |
| 42 | power banks with 10000mah | Pocket Plus |
| 43 | 18W powerbanks | Pocket Plus |
| 44 | powerbanks with dual USB | Pocket Plus |
| 45 | fast charging powerbanks below 3000 | Pocket Plus |
| 46 | powerbanks with 10,000 mAh up to Rs 2000 | Pocket Plus |
| 47 | do you have smart watches with sim support | Orbit Ultra |
| 48 | smart watch eken youtube yanna puluwanda | Orbit Ultra |
| 49 | smart watches with SIM | Orbit Ultra |
| 50 | sim danna puluwan smart watch thiyenawada? | Orbit Ultra |
| 51 | SIM තියෙන smart watch එවන්න | Orbit Ultra |
| 52 | SIM smart watch இருக்கா? | Orbit Ultra |
| 53 | Any watches with YouTube? | Orbit Ultra |
| 54 | smart watches with GPS | Orbit Ultra |
| 55 | AMOLED smart watches | Orbit Ultra |
| 56 | smart watches with Wi-Fi | Orbit Ultra |
| 57 | 4G smart watch | Orbit Ultra |
| 58 | watch with nano SIM | Orbit Ultra |
| 59 | watches with LTE | Orbit Ultra |
| 60 | smart watch eken call ganna puluwanda | Orbit Fit |
| 61 | smart watches with Bluetooth calling | Orbit Fit |
| 62 | Can I make calls on a smart watch? | Orbit Fit |
| 63 | calling smart watches | Orbit Fit |
| 64 | smart watches with sleep tracking | Orbit Fit |
| 65 | smart watch with heart rate sensor | Orbit Fit |
| 66 | Bluetooth calling smart watches under Rs 4000 | Orbit Fit |

## Comparisons

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 67 | Compare Echo Lite and Echo Pro | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |
| 68 | Echo Lite vs Echo Pro | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |
| 69 | Echo Pro versus Echo Lite | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |
| 70 | Difference between Echo Lite and Echo Pro | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |
| 71 | Echo Lite Echo Pro වෙනස මොකක්ද? | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |
| 72 | Echo Lite Echo Pro ஒப்பிடு | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |
| 73 | Echo Lite saha Echo Pro sasandanna | Only Echo Lite and Echo Pro, with Bluetooth versions and the ANC-off condition. |

## Recommendations and upgrades

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 74 | what is the best earbud | Choose from Earbuds. Test pick is Echo Pro. |
| 75 | Which earbuds would you recommend for gaming? | Choose from Earbuds. Test pick is Echo Pro. |
| 76 | best earbuds with ANC under Rs 5000 | Choose from Earbuds. Test pick is Echo Pro. |
| 77 | Recommend an earbud with longer playback | Choose from Earbuds. Test pick is Echo Pro. |
| 78 | hodama earbuds mokakda? | Choose from Earbuds. Test pick is Echo Pro. |
| 79 | Earbuds walin hondama eka mokakda? | Choose from Earbuds. Test pick is Echo Pro. |
| 80 | හොඳම earbuds එක මොකක්ද? | Choose from Earbuds. Test pick is Echo Pro. |
| 81 | சிறந்த earbuds எது? | Choose from Earbuds. Test pick is Echo Pro. |
| 82 | what is the best powerbank | Choose from PowerBanks. Test pick is Pocket Max. |
| 83 | best power bank for travel | Choose from PowerBanks. Test pick is Pocket Max. |
| 84 | Recommend powerbanks for a long trip | Choose from PowerBanks. Test pick is Pocket Max. |
| 85 | Which power bank is best for fast charging? | Choose from PowerBanks. Test pick is Pocket Max. |
| 86 | Powerbank ekak recommend karanna | Choose from PowerBanks. Test pick is Pocket Max. |
| 87 | හොඳම power bank එක මොකක්ද? | Choose from PowerBanks. Test pick is Pocket Max. |
| 88 | சிறந்த powerbank எது? | Choose from PowerBanks. Test pick is Pocket Max. |
| 89 | Recommend a watch with SIM support | Choose from Smart watch. Test pick is Orbit Ultra. |
| 90 | Best smart watch for YouTube? | Choose from Smart watch. Test pick is Orbit Ultra. |
| 91 | which smart watch is best for GPS? | Choose from Smart watch. Test pick is Orbit Ultra. |
| 92 | best smart watch under 9000 | Choose from Smart watch. Test pick is Orbit Ultra. |
| 93 | mevatin hodama eka mokakda | Choose from the displayed pair. Test pick is Echo Pro. |
| 94 | mewalin hondama eka mokakda? | Choose from the displayed pair. Test pick is Echo Pro. |
| 95 | Which of these is best? | Choose from the displayed pair. Test pick is Echo Pro. |
| 96 | මේවලින් හොඳම එක මොකක්ද? | Choose from the displayed pair. Test pick is Echo Pro. |
| 97 | இவற்றில் சிறந்தது எது? | Choose from the displayed pair. Test pick is Echo Pro. |
| 98 | Recommend one of the above products | Choose from the displayed pair. Test pick is Echo Pro. |
| 99 | can you recommend any earbud better than this | Compare with Echo Lite and exclude it from the choices. Test pick is Echo Pro. |
| 100 | something better than Echo Lite? | Compare with Echo Lite and exclude it from the choices. Test pick is Echo Pro. |
| 101 | recommend an upgrade from Echo Lite | Compare with Echo Lite and exclude it from the choices. Test pick is Echo Pro. |
| 102 | mekata wada honda earbud ekak thiyenawada? | Compare with Echo Lite and exclude it from the choices. Test pick is Echo Pro. |

## Individual models

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 103 | Does Echo Lite have ANC? | No ANC |
| 104 | Echo Lite ENC thiyenawada? | ENC for calls |
| 105 | Echo Pro playback eka kochchara da? | 8 hours with ANC off |
| 106 | What codec does Echo Pro support? | AAC codec |
| 107 | Echo Pro gaming mode thiyenawada? | Low latency gaming mode |
| 108 | Can I use wireless charging on Echo Pro? | Wireless charging is not supported |
| 109 | What Bluetooth version does Echo Pro have? | Bluetooth 5.3 |
| 110 | Echo Pro charging port eka mokakda? | USB-C charging |
| 111 | What splash resistance does Echo Pro have? | IPX5 splash resistance |
| 112 | Echo Pro dual device pairing පුළුවන්ද? | Dual device pairing |
| 113 | Echo Pro AAC இருக்கா? | AAC codec |
| 114 | Echo Mini touch controls thiyenawada? | Touch controls |
| 115 | Does Pocket Go have LED indicators? | LED indicators |
| 116 | Pocket Go USB-A output තියෙනවද? | USB-A output |
| 117 | Pocket Plus fast charging wattage? | 18W fast charging |
| 118 | How many USB ports on Pocket Plus? | Dual USB ports |
| 119 | Pocket Max capacity eka kiyada? | 20,000 mAh |
| 120 | Pocket Max cable included? | Built-in cable |
| 121 | Does Pocket Max support PD? | USB-C PD |
| 122 | Pocket Max fast charging இருக்கா? | 22.5W fast charging |
| 123 | Can I watch YouTube on Orbit Basic? | YouTube: No |
| 124 | Does Orbit Basic take a SIM? | SIM not supported |
| 125 | Does Orbit Fit have a SIM slot? | No SIM slot |
| 126 | Orbit Fit eken call ganna puluwanda? | Bluetooth calling requires a paired phone |
| 127 | Can Orbit Fit track sleep? | Sleep tracking |
| 128 | Orbit Fit heart rate බලන්න පුළුවන්ද? | Heart rate sensor |
| 129 | Which SIM size fits Orbit Ultra? | Nano SIM slot |
| 130 | Orbit Ultra eken YouTube yanna puluwanda? | YouTube video playback supported |
| 131 | Orbit Ultra display type? | AMOLED display |
| 132 | Does Orbit Ultra have GPS? | GPS tracking |
| 133 | Orbit Ultra Wi-Fi இருக்கா? | Wi-Fi |
| 134 | Orbit Ultra 4G ද? | 4G LTE |

## Recommendations during an outage

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 135 | Best earbuds below Rs 4,500 | Echo Mini · 6 hours |
| 136 | Cheapest power bank please | Pocket Go · 1,990 |
| 137 | Which powerbank has the best charging speed? | Pocket Max · 22.5W |
| 138 | Best power bank up to 2k | Pocket Plus · 10000 mAh |

## No qualifying products

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 139 | Any ANC earbuds under Rs 4500? | No product cards. |
| 140 | Send powerbanks below Rs 1500 | No product cards. |
| 141 | smart watches below Rs 2000 | No product cards. |
| 142 | Show me earbuds under 1800 | No product cards. |

## Clothing, bags and kitchenware

| # | Customer question | Expected result or evidence |
| --- | --- | --- |
| 143 | What is the fabric of Coast Tee? | 100% cotton |
| 144 | Coast Tee eka slim fit da? | Relaxed fit |
| 145 | Coast Tee hand wash karanna puluwanda? | Hand wash only |
| 146 | Coast Tee එක machine wash කරන්න පුළුවන්ද? | Do not machine wash |
| 147 | Coast Tee fabric thickness? | 180 GSM fabric |
| 148 | Coast Tee colour fade wenawada? | Colour may fade in direct sunlight |
| 149 | Coast Tee size M chest measurement? | M chest measures 38 inches |
| 150 | Coast Tee cotton இருக்கா? | 100% cotton |
| 151 | Does Metro Bag fit a laptop? | Laptop pocket fits up to 14 inches |
| 152 | Metro Bag eke zip thiyenawada? | Two zip pockets |
| 153 | Metro Bag shoulder strap adjustable da? | Adjustable shoulder strap |
| 154 | What comes in the box with Metro Bag? | Box includes a rain cover |
| 155 | Metro Bag lining material? | Polyester lining |
| 156 | Metro Bag එකේ capacity එක? | Capacity 18 litres |
| 157 | Metro Bag bottle holder இருக்கா? | Side bottle holder |
| 158 | Can I put Lake Cup in the dishwasher? | Dishwasher safe |
| 159 | Lake Cup microwave safe da? | Do not microwave |
| 160 | Lake Cup ekata ml kiyak allanawada? | 350 mL |
| 161 | Lake Cup lid eka included da? | Lid sold separately |
| 162 | Lake Cup material eka mokakda? | Stoneware ceramic |
| 163 | Lake Cup එකේ height එක කීයද? | Height 9 cm |
