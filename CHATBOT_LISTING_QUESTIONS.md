# Multilingual listing questions

These 520 messages cover 130 seller facts across 26 fictional products. Each group uses an English question, a Romanized Sinhala question, and Sinhala and Tamil requests for the same topic. The last two use mixed-language phrasing. The expected evidence is the listing text the answer should use. When it answers only part of a question, the shop should flag the missing information.

The [conversation tests](backend/tests/test_listing_questions.py) run each message through website, WhatsApp and Messenger sessions. Products and evidence come from [the synthetic listings](backend/tests/data/shopping_facts.txt).

## Wave Air

**Expected evidence**  Multipoint connects to two devices at once.

1. Wave Air - Can I use multipoint with a phone and a laptop together?
2. Wave Air eke Multipoint eken devices dekak ekapara connect karanna puluwanda?
3. Wave Air එකේ multipoint ගැන විස්තර කියන්න පුළුවන්ද?
4. Wave Air இல் multipoint பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Microphone noise reduction works during calls only.

5. Wave Air - Does microphone noise reduction work while listening to music?
6. Wave Air eke Microphone noise reduction music ahaddi weda da?
7. Wave Air ගැන අහන්නේ. microphone කොහොමද?
8. Wave Air வாங்க நினைக்கிறேன். microphone எப்படி இருக்கும்?

**Expected evidence**  Silicone ear tips come in small, medium and large.

9. Wave Air - Which ear tips come in the box?
10. Wave Air eke Small ear tips ekath ekka enawada?
11. Wave Air එකට අදාළ ear tips විස්තර ටික එවන්න.
12. Wave Air இன் ear tips விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Game mode has a stated latency of 60 ms.

13. Wave Air - What latency does game mode offer?
14. Wave Air eke Gaming latency eka ms kiyada?
15. Wave Air එකේ latency ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
16. Wave Air பற்றிய விளக்கத்தில் latency பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  The case adds up to 20 hours of listening.

17. Wave Air - How much extra listening does the case give me?
18. Wave Air eke Case eken amathara hours kiyak hambenawada?
19. Wave Air ගන්න කලින් case ගැන දැනගන්න ඕන.
20. Wave Air வாங்கும் முன் case பற்றி தெரிந்துகொள்ள வேண்டும்.

## Pulse Max

**Expected evidence**  Transparency mode passes outside sound through.

21. Pulse Max - Can I hear traffic using transparency mode?
22. Pulse Max eke Transparency mode dammama eliye sadde ahenawada?
23. Pulse Max එකේ transparency mode ගැන විස්තර කියන්න පුළුවන්ද?
24. Pulse Max இல் transparency mode பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Automatic ear detection pauses music when removed.

25. Pulse Max - Does ear detection pause a song when I take one out?
26. Pulse Max eke Ear detection eken song eka pause wenawada?
27. Pulse Max ගැන අහන්නේ. ear detection කොහොමද?
28. Pulse Max வாங்க நினைக்கிறேன். ear detection எப்படி இருக்கும்?

**Expected evidence**  The codec options are SBC and AAC only.

29. Pulse Max - Does it have an LDAC codec option?
30. Pulse Max eke LDAC codec eka support karanawada?
31. Pulse Max එකට අදාළ codec විස්තර ටික එවන්න.
32. Pulse Max இன் codec விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  IPX4 sweat resistance is for exercise only.

33. Pulse Max - Is the sweat rating meant for workouts?
34. Pulse Max eke Gym ekata sweat resistance thiyenawada?
35. Pulse Max එකේ sweat ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
36. Pulse Max பற்றிய விளக்கத்தில் sweat பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Hold both touch pads for 10 seconds to reset.

37. Pulse Max - How do I reset both sides?
38. Pulse Max eke Reset karanna touch pads kochchara wela allan innada?
39. Pulse Max ගන්න කලින් reset ගැන දැනගන්න ඕන.
40. Pulse Max வாங்கும் முன் reset பற்றி தெரிந்துகொள்ள வேண்டும்.

## Trail One

**Expected evidence**  GPS tracking needs a connected phone.

41. Trail One - Can I use GPS without carrying my phone?
42. Trail One eke Phone eka nathuwa GPS weda da?
43. Trail One එකේ GPS ගැන විස්තර කියන්න පුළුවන්ද?
44. Trail One இல் GPS பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Fits a standard 22 mm strap.

45. Trail One - What width strap should I buy?
46. Trail One eke Strap eka mm kiyada?
47. Trail One ගැන අහන්නේ. strap කොහොමද?
48. Trail One வாங்க நினைக்கிறேன். strap எப்படி இருக்கும்?

**Expected evidence**  WhatsApp notifications are read only.

49. Trail One - Can I reply to WhatsApp notifications from my wrist?
50. Trail One eke WhatsApp notifications walata reply karanna puluwanda?
51. Trail One එකට අදාළ notifications විස්තර ටික එවන්න.
52. Trail One இன் notifications விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The screen stays on for up to 15 seconds.

53. Trail One - How long does the screen stay on after a tap?
54. Trail One eke Screen eka seconds kiyak on wela thiyenawada?
55. Trail One එකේ screen ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
56. Trail One பற்றிய விளக்கத்தில் screen பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Sync your activities with the FitGo app.

57. Trail One - Which app do I need to sync my steps?
58. Trail One eke Steps sync karanna ona app eka mokakda?
59. Trail One ගන්න කලින් sync ගැන දැනගන්න ඕන.
60. Trail One வாங்கும் முன் sync பற்றி தெரிந்துகொள்ள வேண்டும்.

## Orbit Neo

**Expected evidence**  eSIM activation requires a compatible carrier.

61. Orbit Neo - Does eSIM activation depend on the network?
62. Orbit Neo eke eSIM activate karanna network eka support karanna oneda?
63. Orbit Neo එකේ eSIM ගැන විස්තර කියන්න පුළුවන්ද?
64. Orbit Neo இல் eSIM பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Built-in speaker supports hands-free calls.

65. Orbit Neo - Can I answer through the speaker?
66. Orbit Neo eke Speaker eken hands-free katha karanna puluwanda?
67. Orbit Neo ගැන අහන්නේ. speaker කොහොමද?
68. Orbit Neo வாங்க நினைக்கிறேன். speaker எப்படி இருக்கும்?

**Expected evidence**  The display is a 1.8 inch LCD.

69. Orbit Neo - Is the display OLED or LCD?
70. Orbit Neo eke Display eka LCD da OLED da?
71. Orbit Neo එකට අදාළ display විස්තර ටික එවන්න.
72. Orbit Neo இன் display விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The alarm vibrates without a phone connection.

73. Orbit Neo - Can the alarm vibrate while disconnected?
74. Orbit Neo eke Phone eka nathuwath alarm eka vibrate wenawada?
75. Orbit Neo එකේ alarm ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
76. Orbit Neo பற்றிய விளக்கத்தில் alarm பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Magnetic charging dock included in the box.

77. Orbit Neo - Is a charging dock supplied?
78. Orbit Neo eke Charging dock ekata wenama gewanna oneda?
79. Orbit Neo ගන්න කලින් charging dock ගැන දැනගන්න ඕන.
80. Orbit Neo வாங்கும் முன் charging dock பற்றி தெரிந்துகொள்ள வேண்டும்.

## Volt Go

**Expected evidence**  One port delivers 20 W maximum output.

81. Volt Go - What is the highest output on one port?
82. Volt Go eke Single port output eka watts kiyada?
83. Volt Go එකේ output ගැන විස්තර කියන්න පුළුවන්ද?
84. Volt Go இல் output பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  A full recharge takes about 6 hours with an 18 W adapter.

85. Volt Go - How long to recharge with my 18 W adapter?
86. Volt Go eke 18W adapter eken recharge wenna kochchara wela yanawada?
87. Volt Go ගැන අහන්නේ. recharge කොහොමද?
88. Volt Go வாங்க நினைக்கிறேன். recharge எப்படி இருக்கும்?

**Expected evidence**  Pass through charging is not supported.

89. Volt Go - Can I charge it and my phone with pass through at once?
90. Volt Go eke Pass through charging karanna puluwanda?
91. Volt Go එකට අදාළ pass through විස්තර ටික එවන්න.
92. Volt Go இன் pass through விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The indicator has four LED lights.

93. Volt Go - Does the indicator show an exact percentage?
94. Volt Go eke Indicator eke percentage eka pennanawada?
95. Volt Go එකේ indicator ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
96. Volt Go பற்றிய விளக்கத்தில் indicator பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Net weight is 210 g.

97. Volt Go - What is the weight without the packaging?
98. Volt Go eke Packing nathuwa weight eka kiyada?
99. Volt Go ගන්න කලින් weight ගැන දැනගන්න ඕන.
100. Volt Go வாங்கும் முன் weight பற்றி தெரிந்துகொள்ள வேண்டும்.

## Volt Slim

**Expected evidence**  Rated output capacity is 6200 mAh at 5 V.

101. Volt Slim - What is the rated capacity at 5 V?
102. Volt Slim eke 5V waladi capacity eka mAh kiyada?
103. Volt Slim එකේ capacity ගැන විස්තර කියන්න පුළුවන්ද?
104. Volt Slim இல் capacity பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Built-in cable has a USB-C plug.

105. Volt Slim - Is the built-in cable Lightning or USB-C?
106. Volt Slim eke Built in cable eka iPhone Lightning ekakda?
107. Volt Slim ගැන අහන්නේ. cable කොහොමද?
108. Volt Slim வாங்க நினைக்கிறேன். cable எப்படி இருக்கும்?

**Expected evidence**  Wireless charging is limited to 7.5 W.

109. Volt Slim - What wireless speed will I get?
110. Volt Slim eke Wireless charging speed eka kochcharada?
111. Volt Slim එකට අදාළ wireless විස්තර ටික එවන්න.
112. Volt Slim இன் wireless விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Trickle mode is intended for low-power accessories.

113. Volt Slim - Can I charge earbuds using trickle mode?
114. Volt Slim eke Earbuds walata trickle mode use karanna puluwanda?
115. Volt Slim එකේ trickle mode ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
116. Volt Slim பற்றிய விளக்கத்தில் trickle mode பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Two ports share 15 W when used together.

117. Volt Slim - What happens to the power if I use both ports?
118. Volt Slim eke Ports dekama use kaloth watts kiyada?
119. Volt Slim ගන්න කලින් ports ගැන දැනගන්න ඕන.
120. Volt Slim வாங்கும் முன் ports பற்றி தெரிந்துகொள்ள வேண்டும்.

## Swift Plug

**Expected evidence**  Input voltage range is 100 to 240 V.

121. Swift Plug - Which input voltage range does it accept?
122. Swift Plug eke Input voltage range eka mokakda?
123. Swift Plug එකේ voltage ගැන විස්තර කියන්න පුළුවන්ද?
124. Swift Plug இல் voltage பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Plug type is UK three pin.

125. Swift Plug - Is this a two or three pin plug type?
126. Swift Plug eke Plug type eka three pin da?
127. Swift Plug ගැන අහන්නේ. plug type කොහොමද?
128. Swift Plug வாங்க நினைக்கிறேன். plug type எப்படி இருக்கும்?

**Expected evidence**  PPS support is available on the USB-C port only.

129. Swift Plug - Which socket has PPS support?
130. Swift Plug eke PPS support karanne mona port ekada?
131. Swift Plug එකට අදාළ PPS විස්තර ටික එවන්න.
132. Swift Plug இன் PPS விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The adapter comes without a cable.

133. Swift Plug - Is there a cable packed with the adapter?
134. Swift Plug eke Adapter eka ekka cable ekak enawada?
135. Swift Plug එකේ adapter ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
136. Swift Plug பற்றிய விளக்கத்தில் adapter பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Power sharing reduces the main port to 45 W.

137. Swift Plug - How does power sharing affect the first socket?
138. Swift Plug eke Power sharing dammama main port eke watts adu wenawada?
139. Swift Plug ගන්න කලින් power sharing ගැන දැනගන්න ඕන.
140. Swift Plug வாங்கும் முன் power sharing பற்றி தெரிந்துகொள்ள வேண்டும்.

## Link Flex

**Expected evidence**  Cable length is 1.5 metres.

141. Link Flex - What is the end-to-end length?
142. Link Flex eke Cable eke length eka meters kiyada?
143. Link Flex එකේ length ගැන විස්තර කියන්න පුළුවන්ද?
144. Link Flex இல் length பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Data transfer speed is up to 480 Mbps.

145. Link Flex - Is this for charging only or does it allow data transfer?
146. Link Flex eke Data transfer karanna puluwanda?
147. Link Flex ගැන අහන්නේ. data transfer කොහොමද?
148. Link Flex வாங்க நினைக்கிறேன். data transfer எப்படி இருக்கும்?

**Expected evidence**  Video output is not supported.

149. Link Flex - Can I use video output with a monitor?
150. Link Flex eke Monitor ekata video output denna puluwanda?
151. Link Flex එකට අදාළ video output විස්තර ටික එවන්න.
152. Link Flex இன் video output விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The outer braiding is nylon.

153. Link Flex - What material is used for the braiding?
154. Link Flex eke Braiding eka nylon da?
155. Link Flex එකේ braiding ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
156. Link Flex பற்றிய விளக்கத்தில் braiding பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Both connector ends are USB-C.

157. Link Flex - What connector is at the laptop end?
158. Link Flex eke Connector deka ma type C da?
159. Link Flex ගන්න කලින් connector ගැන දැනගන්න ඕන.
160. Link Flex வாங்கும் முன் connector பற்றி தெரிந்துகொள்ள வேண்டும்.

## View Hub

**Expected evidence**  HDMI requires DisplayPort Alt Mode on the host.

161. View Hub - What does my phone need for HDMI to work?
162. View Hub eke HDMI weda karanna phone eke monawada thiyenna one?
163. View Hub එකේ HDMI ගැන විස්තර කියන්න පුළුවන්ද?
164. View Hub இல் HDMI பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Maximum refresh rate at 4K is 30 Hz.

165. View Hub - What refresh rate is possible at 4K?
166. View Hub eke 4K refresh rate eka 60Hz da?
167. View Hub ගැන අහන්නේ. refresh rate කොහොමද?
168. View Hub வாங்க நினைக்கிறேன். refresh rate எப்படி இருக்கும்?

**Expected evidence**  The card reader accepts SD and microSD.

169. View Hub - Does the card reader take a microSD card?
170. View Hub eke Card reader ekata microSD danna puluwanda?
171. View Hub එකට අදාළ card reader විස්තර ටික එවන්න.
172. View Hub இன் card reader விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Ethernet is limited to 100 Mbps.

173. View Hub - Will Ethernet handle gigabit speed?
174. View Hub eke Ethernet speed eka gigabit da?
175. View Hub එකේ Ethernet ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
176. View Hub பற்றிய விளக்கத்தில் Ethernet பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Power delivery passes up to 85 W to the laptop.

177. View Hub - How much power delivery reaches the computer?
178. View Hub eke Laptop ekata power delivery watts kiyak enawada?
179. View Hub ගන්න කලින් power delivery ගැන දැනගන්න ඕන.
180. View Hub வாங்கும் முன் power delivery பற்றி தெரிந்துகொள்ள வேண்டும்.

## Track Mouse

**Expected evidence**  DPI switches between 800, 1200 and 1600.

181. Track Mouse - Can I change DPI without software?
182. Track Mouse eke DPI levels monawada?
183. Track Mouse එකේ DPI ගැන විස්තර කියන්න පුළුවන්ද?
184. Track Mouse இல் DPI பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  USB receiver is stored under the cover.

185. Track Mouse - Where is the receiver kept?
186. Track Mouse eke Receiver eka koheda thiyenne?
187. Track Mouse ගැන අහන්නේ. receiver කොහොමද?
188. Track Mouse வாங்க நினைக்கிறேன். receiver எப்படி இருக்கும்?

**Expected evidence**  Six buttons include two side buttons.

189. Track Mouse - How many buttons are on the side?
190. Track Mouse eke Side buttons dekak thiyenawada?
191. Track Mouse එකට අදාළ buttons විස්තර ටික එවන්න.
192. Track Mouse இன் buttons விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Uses one AA battery, sold separately.

193. Track Mouse - Is a battery included in the package?
194. Track Mouse eke AA battery eka hambenawada?
195. Track Mouse එකේ battery ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
196. Track Mouse பற்றிய விளக்கத்தில் battery பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Handedness is right hand only.

197. Track Mouse - Is the handedness suitable for left handed use?
198. Track Mouse eke Handedness eka left hand ekatath hari da?
199. Track Mouse ගන්න කලින් handedness ගැන දැනගන්න ඕන.
200. Track Mouse வாங்கும் முன் handedness பற்றி தெரிந்துகொள்ள வேண்டும்.

## Key Deck

**Expected evidence**  US layout with 87 keys.

201. Key Deck - Does the layout include a separate number pad?
202. Key Deck eke Layout eke keys kiyak thiyenawada?
203. Key Deck එකේ layout ගැන විස්තර කියන්න පුළුවන්ද?
204. Key Deck இல் layout பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Brown tactile switches are factory fitted.

205. Key Deck - Which switches come preinstalled?
206. Key Deck eke Switches brown da red da?
207. Key Deck ගැන අහන්නේ. switches කොහොමද?
208. Key Deck வாங்க நினைக்கிறேன். switches எப்படி இருக்கும்?

**Expected evidence**  White backlight has three brightness levels.

209. Key Deck - Can I change the backlight colour?
210. Key Deck eke Backlight brightness levels kiyada?
211. Key Deck එකට අදාළ backlight විස්තර ටික එවන්න.
212. Key Deck இன் backlight விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Bluetooth pairing stores three devices.

213. Key Deck - How many devices can I save for pairing?
214. Key Deck eke Bluetooth pairing devices kiyak save wenawada?
215. Key Deck එකේ pairing ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
216. Key Deck பற்றிய விளக்கத்தில் pairing பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  PBT keycaps are removable.

217. Key Deck - Can I pull off the keycaps for cleaning?
218. Key Deck eke Keycaps galawanna puluwanda?
219. Key Deck ගන්න කලින් keycaps ගැන දැනගන්න ඕන.
220. Key Deck வாங்கும் முன் keycaps பற்றி தெரிந்துகொள்ள வேண்டும்.

## Beam Mini

**Expected evidence**  Brightness is rated at 250 ANSI lumens.

221. Beam Mini - What is the ANSI brightness rating?
222. Beam Mini eke Brightness eka ANSI lumens kiyada?
223. Beam Mini එකේ brightness ගැන විස්තර කියන්න පුළුවන්ද?
224. Beam Mini இல் brightness பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Native resolution is 720p with 1080p input.

225. Beam Mini - What resolution does it actually project?
226. Beam Mini eke Native resolution eka 1080p da?
227. Beam Mini ගැන අහන්නේ. resolution කොහොමද?
228. Beam Mini வாங்க நினைக்கிறேன். resolution எப்படி இருக்கும்?

**Expected evidence**  Recommended throw distance is 1.2 to 3 metres.

229. Beam Mini - What throw distance works in a small room?
230. Beam Mini eke Throw distance eka meters kiyada?
231. Beam Mini එකට අදාළ throw distance විස්තර ටික එවන්න.
232. Beam Mini இன் throw distance விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Manual focus uses the side dial.

233. Beam Mini - Does focus adjust automatically?
234. Beam Mini eke Focus eka auto da manual da?
235. Beam Mini එකේ focus ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
236. Beam Mini பற்றிய விளக்கத்தில் focus பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  A standard tripod thread is built in.

237. Beam Mini - Can I mount this on a tripod?
238. Beam Mini eke Tripod ekakata fix karanna puluwanda?
239. Beam Mini ගන්න කලින් tripod ගැන දැනගන්න ඕන.
240. Beam Mini வாங்கும் முன் tripod பற்றி தெரிந்துகொள்ள வேண்டும்.

## Sound Cube

**Expected evidence**  Stereo pairing requires two identical units.

241. Sound Cube - Can stereo pairing work with a different model?
242. Sound Cube eke Stereo karanna ekama model eke deka oneda?
243. Sound Cube එකේ stereo ගැන විස්තර කියන්න පුළුවන්ද?
244. Sound Cube இல் stereo பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  AUX input takes a 3.5 mm jack.

245. Sound Cube - What AUX jack size should I use?
246. Sound Cube eke AUX cable eka 3.5mm da?
247. Sound Cube ගැන අහන්නේ. AUX කොහොමද?
248. Sound Cube வாங்க நினைக்கிறேன். AUX எப்படி இருக்கும்?

**Expected evidence**  FM radio needs a connected cable as an antenna.

249. Sound Cube - Will radio work without the cable?
250. Sound Cube eke Cable eka nathuwa radio ahanna puluwanda?
251. Sound Cube එකට අදාළ radio විස්තර ටික එවන්න.
252. Sound Cube இன் radio விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Bluetooth range is up to 10 metres in open space.

253. Sound Cube - What is the range outdoors?
254. Sound Cube eke Eliye bluetooth range eka kiyada?
255. Sound Cube එකේ range ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
256. Sound Cube பற்றிய விளக்கத்தில் range பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Runtime is up to 6 hours at half volume.

257. Sound Cube - What runtime can I expect at half volume?
258. Sound Cube eke Half volume dammama runtime eka kiyada?
259. Sound Cube ගන්න කලින් runtime ගැන දැනගන්න ඕන.
260. Sound Cube வாங்கும் முன் runtime பற்றி தெரிந்துகொள்ள வேண்டும்.

## Frame Clear

**Expected evidence**  Compatibility is limited to the Pixel 8 model.

261. Frame Clear - Does compatibility extend to Pixel 8 Pro?
262. Frame Clear eke Pixel 8 Pro ekath compatibility list eke thiyenawada?
263. Frame Clear එකේ compatibility ගැන විස්තර කියන්න පුළුවන්ද?
264. Frame Clear இல் compatibility பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Raised edges protect the screen when face down.

265. Frame Clear - Are the edges raised around the front?
266. Frame Clear eke Screen eka wata edges usata thiyenawada?
267. Frame Clear ගැන අහන්නේ. edges කොහොමද?
268. Frame Clear வாங்க நினைக்கிறேன். edges எப்படி இருக்கும்?

**Expected evidence**  No magnets are fitted inside the case.

269. Frame Clear - Are there magnets built into the case?
270. Frame Clear eke Case eke magnets thiyenawada?
271. Frame Clear එකට අදාළ magnets විස්තර ටික එවන්න.
272. Frame Clear இன் magnets விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The finish is frosted rather than glossy.

273. Frame Clear - Does the finish look shiny?
274. Frame Clear eke Finish eka glossy da?
275. Frame Clear එකේ finish ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
276. Frame Clear பற்றிய விளக்கத்தில் finish பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  A single cutout surrounds the rear cameras.

277. Frame Clear - Does each camera have its own cutout?
278. Frame Clear eke Camera cutout eka thani ekakda?
279. Frame Clear ගන්න කලින් cutout ගැන දැනගන්න ඕන.
280. Frame Clear வாங்கும் முன் cutout பற்றி தெரிந்துகொள்ள வேண்டும்.

## Urban Pack

**Expected evidence**  Padded laptop sleeve fits up to 15.6 inches.

281. Urban Pack - Can the laptop sleeve hold a 16 inch notebook?
282. Urban Pack eke Laptop sleeve ekata inch 16 ekak daanna puluwanda?
283. Urban Pack එකේ laptop sleeve ගැන විස්තර කියන්න පුළුවන්ද?
284. Urban Pack இல் laptop sleeve பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  There are three zipped compartments.

285. Urban Pack - How many compartments can I zip shut?
286. Urban Pack eke Zip compartments kiyak thiyenawada?
287. Urban Pack ගැන අහන්නේ. compartments කොහොමද?
288. Urban Pack வாங்க நினைக்கிறேன். compartments எப்படி இருக்கும்?

**Expected evidence**  Detachable rain cover is included.

289. Urban Pack - Does the price include a rain cover?
290. Urban Pack eke Rain cover ekath ekka enawada?
291. Urban Pack එකට අදාළ rain cover විස්තර ටික එවන්න.
292. Urban Pack இன் rain cover விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  External dimensions are 45 by 30 by 18 cm.

293. Urban Pack - What are its outside dimensions?
294. Urban Pack eke Bag eke dimensions tika kiyannako?
295. Urban Pack එකේ dimensions ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
296. Urban Pack பற்றிய விளக்கத்தில் dimensions பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Mesh padding covers both shoulder straps.

297. Urban Pack - Is there padding on the shoulder straps?
298. Urban Pack eke Straps deke padding thiyenawada?
299. Urban Pack ගන්න කලින් padding ගැන දැනගන්න ඕන.
300. Urban Pack வாங்கும் முன் padding பற்றி தெரிந்துகொள்ள வேண்டும்.

## Coast Polo

**Expected evidence**  Fabric is a blend of 60% cotton and 40% polyester.

301. Coast Polo - Is this pure cotton fabric or a blend?
302. Coast Polo eke Fabric eka pure cotton da?
303. Coast Polo එකේ fabric ගැන විස්තර කියන්න පුළුවන්ද?
304. Coast Polo இல் fabric பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Ribbed collar has two buttons.

305. Coast Polo - How many buttons are on the collar?
306. Coast Polo eke Collar eke buttons kiyak thiyenawada?
307. Coast Polo ගැන අහන්නේ. collar කොහොමද?
308. Coast Polo வாங்க நினைக்கிறேன். collar எப்படி இருக்கும்?

**Expected evidence**  Large chest measurement is 42 inches.

309. Coast Polo - What is the chest measurement for large?
310. Coast Polo eke Large chest eka inches kiyada?
311. Coast Polo එකට අදාළ chest විස්තර ටික එවන්න.
312. Coast Polo இன் chest விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Cold wash only, do not tumble dry.

313. Coast Polo - Can I use a hot wash?
314. Coast Polo eke Hot wash ekata danna puluwanda?
315. Coast Polo එකේ wash ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
316. Coast Polo பற்றிய விளக்கத்தில் wash பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Allow for up to 3% shrinkage after washing.

317. Coast Polo - How much shrinkage is expected?
318. Coast Polo eke Wash kalama shrinkage eka kochchara da?
319. Coast Polo ගන්න කලින් shrinkage ගැන දැනගන්න ඕන.
320. Coast Polo வாங்கும் முன் shrinkage பற்றி தெரிந்துகொள்ள வேண்டும்.

## City Runner

**Expected evidence**  The sole is made from natural rubber.

321. City Runner - Is the sole foam or rubber?
322. City Runner eke Sole eka rubber da?
323. City Runner එකේ sole ගැන විස්තර කියන්න පුළුවන්ද?
324. City Runner இல் sole பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  The insole can be removed.

325. City Runner - Can I replace the insole?
326. City Runner eke Insole eka galawanna puluwanda?
327. City Runner ගැන අහන්නේ. insole කොහොමද?
328. City Runner வாங்க நினைக்கிறேன். insole எப்படி இருக்கும்?

**Expected evidence**  The fit is narrow at the toes.

329. City Runner - Is the fit good for wide feet?
330. City Runner eke Fit eka wide feet walata hari da?
331. City Runner එකට අදාළ fit විස්තර ටික එවන්න.
332. City Runner இன் fit விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  A spare pair of laces is supplied.

333. City Runner - Do extra laces come with it?
334. City Runner eke Spare laces hambenawada?
335. City Runner එකේ laces ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
336. City Runner பற்றிய விளக்கத்தில் laces பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Size chart shows EU 42 for a 26.5 cm foot.

337. City Runner - Which EU number on the size chart fits 26.5 cm?
338. City Runner eke 26.5cm walata size chart eke mona number ekada?
339. City Runner ගන්න කලින් size chart ගැන දැනගන්න ඕන.
340. City Runner வாங்கும் முன் size chart பற்றி தெரிந்துகொள்ள வேண்டும்.

## Desk Glow

**Expected evidence**  Touch dimmer has five steps.

341. Desk Glow - How many levels does the dimmer have?
342. Desk Glow eke Dimmer eke steps kiyada?
343. Desk Glow එකේ dimmer ගැන විස්තර කියන්න පුළුවන්ද?
344. Desk Glow இல் dimmer பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Timer turns the lamp off after 30 minutes.

345. Desk Glow - When does the timer switch it off?
346. Desk Glow eke Timer eka minutes kiyada?
347. Desk Glow ගැන අහන්නේ. timer කොහොමද?
348. Desk Glow வாங்க நினைக்கிறேன். timer எப்படி இருக்கும்?

**Expected evidence**  Colour temperature adjusts from 3000 K to 6000 K.

349. Desk Glow - What colour temperature can I select?
350. Desk Glow eke Colour temperature range eka mokakda?
351. Desk Glow එකට අදාළ colour temperature විස්තර ටික එවන්න.
352. Desk Glow இன் colour temperature விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Power source is a 5 V USB adapter.

353. Desk Glow - Which power source does the lamp need?
354. Desk Glow eke Power source ekata USB adapter ekak hari da?
355. Desk Glow එකේ power source ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
356. Desk Glow பற்றிய விளக்கத்தில் power source பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Flexible neck bends through 180 degrees.

357. Desk Glow - How far can I bend the neck?
358. Desk Glow eke Neck eka bend karanna puluwanda?
359. Desk Glow ගන්න කලින් neck ගැන දැනගන්න ඕන.
360. Desk Glow வாங்கும் முன் neck பற்றி தெரிந்துகொள்ள வேண்டும்.

## Fresh Flask

**Expected evidence**  Insulation keeps drinks cold for up to 12 hours.

361. Fresh Flask - How long does insulation keep water cold?
362. Fresh Flask eke Insulation eken paya kiyak cool thiyagannawada?
363. Fresh Flask එකේ insulation ගැන විස්තර කියන්න පුළුවන්ද?
364. Fresh Flask இல் insulation பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  The lid must be hand washed.

365. Fresh Flask - Can the lid go into a dishwasher?
366. Fresh Flask eke Lid eka dishwasher ekata danna puluwanda?
367. Fresh Flask ගැන අහන්නේ. lid කොහොමද?
368. Fresh Flask வாங்க நினைக்கிறேன். lid எப்படி இருக்கும்?

**Expected evidence**  Reusable straw included.

369. Fresh Flask - Do I need to buy a straw separately?
370. Fresh Flask eke Straw ekath ekka denawada?
371. Fresh Flask එකට අදාළ straw විස්තර ටික එවන්න.
372. Fresh Flask இன் straw விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Usable volume is 750 mL.

373. Fresh Flask - What is the usable volume in millilitres?
374. Fresh Flask eke Volume eka ml kiyada?
375. Fresh Flask එකේ volume ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
376. Fresh Flask பற்றிய விளக்கத்தில் volume பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Inner wall uses grade 304 stainless steel.

377. Fresh Flask - What grade of steel touches the drink?
378. Fresh Flask eke Steel grade eka 304 da?
379. Fresh Flask ගන්න කලින් steel ගැන දැනගන්න ඕන.
380. Fresh Flask வாங்கும் முன் steel பற்றி தெரிந்துகொள்ள வேண்டும்.

## Cook Pot

**Expected evidence**  Induction cooking is supported.

381. Cook Pot - Can I use an induction cooker?
382. Cook Pot eke Induction cooker ekata hari da?
383. Cook Pot එකේ induction ගැන විස්තර කියන්න පුළුවන්ද?
384. Cook Pot இல் induction பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Ceramic coating needs non-metal utensils.

385. Cook Pot - Can I use a metal spoon on the coating?
386. Cook Pot eke Coating ekata metal spoon eka hondada?
387. Cook Pot ගැන අහන්නේ. coating කොහොමද?
388. Cook Pot வாங்க நினைக்கிறேன். coating எப்படி இருக்கும்?

**Expected evidence**  Base diameter measures 24 cm.

389. Cook Pot - What diameter is the bottom?
390. Cook Pot eke Base diameter eka cm kiyada?
391. Cook Pot එකට අදාළ diameter විස්තර ටික එවන්න.
392. Cook Pot இன் diameter விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The handle is detachable.

393. Cook Pot - Is the handle fixed permanently?
394. Cook Pot eke Handle eka galawanna puluwanda?
395. Cook Pot එකේ handle ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
396. Cook Pot பற்றிய விளக்கத்தில் handle பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Oven use is allowed up to 180 C without the lid.

397. Cook Pot - Can I put the lid in the oven too?
398. Cook Pot eke Lid eka ekka oven ekata danna puluwanda?
399. Cook Pot ගන්න කලින් oven ගැන දැනගන්න ඕන.
400. Cook Pot வாங்கும் முன் oven பற்றி தெரிந்துகொள்ள வேண்டும்.

## Daily Box

**Expected evidence**  Freezer safe down to minus 18 C.

401. Daily Box - Is this safe in the freezer?
402. Daily Box eke Freezer eke thiyanna puluwanda?
403. Daily Box එකේ freezer ගැන විස්තර කියන්න පුළුවන්ද?
404. Daily Box இல் freezer பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Silicone seal is removable for cleaning.

405. Daily Box - Can I remove the seal to clean it?
406. Daily Box eke Seal eka galawala hodanna puluwanda?
407. Daily Box ගැන අහන්නේ. seal කොහොමද?
408. Daily Box வாங்க நினைக்கிறேன். seal எப்படி இருக்கும்?

**Expected evidence**  The divider is fixed in place.

409. Daily Box - Can I adjust the divider?
410. Daily Box eke Divider eka move karanna puluwanda?
411. Daily Box එකට අදාළ divider විස්තර ටික එවන්න.
412. Daily Box இன் divider விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Microwave only with the lid removed.

413. Daily Box - Should I remove the lid before using the microwave?
414. Daily Box eke Microwave karaddi lid eka galawanna oneda?
415. Daily Box එකේ microwave ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
416. Daily Box பற்றிய விளக்கத்தில் microwave பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Stacking works with other boxes of the same size.

417. Daily Box - Does stacking work with a smaller box?
418. Daily Box eke Stacking karanna same size oneda?
419. Daily Box ගන්න කලින් stacking ගැන දැනගන්න ඕන.
420. Daily Box வாங்கும் முன் stacking பற்றி தெரிந்துகொள்ள வேண்டும்.

## Fold Stand

**Expected evidence**  Angle adjusts between 15 and 60 degrees.

421. Fold Stand - How far can I change the angle?
422. Fold Stand eke Angle eka degrees kiyak adjust karanna puluwanda?
423. Fold Stand එකේ angle ගැන විස්තර කියන්න පුළුවන්ද?
424. Fold Stand இல் angle பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Maximum load is 5 kg.

425. Fold Stand - What load can the stand take?
426. Fold Stand eke Load eka kg kiyak daranna puluwanda?
427. Fold Stand ගැන අහන්නේ. load කොහොමද?
428. Fold Stand வாங்க நினைக்கிறேன். load எப்படி இருக்கும்?

**Expected evidence**  Height extends up to 28 cm.

429. Fold Stand - What is the maximum height?
430. Fold Stand eke Height eka kochchara ussanna puluwanda?
431. Fold Stand එකට අදාළ height විස්තර ටික එවන්න.
432. Fold Stand இன் height விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The base uses anti-slip pads.

433. Fold Stand - Will the base slide on a desk?
434. Fold Stand eke Base eke anti slip pads thiyenawada?
435. Fold Stand එකේ base ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
436. Fold Stand பற்றிய விளக்கத்தில் base பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  When folded it measures 25 by 5 cm.

437. Fold Stand - How large is it when folded?
438. Fold Stand eke Folded size eka kochchara da?
439. Fold Stand ගන්න කලින් folded ගැන දැනගන්න ඕන.
440. Fold Stand வாங்கும் முன் folded பற்றி தெரிந்துகொள்ள வேண்டும்.

## Room Breeze

**Expected evidence**  Three fan speed settings are available.

441. Room Breeze - How many speed settings does it have?
442. Room Breeze eke Speed levels kiyak thiyenawada?
443. Room Breeze එකේ speed ගැන විස්තර කියන්න පුළුවන්ද?
444. Room Breeze இல் speed பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Oscillation covers 90 degrees.

445. Room Breeze - Does oscillation cover the whole room?
446. Room Breeze eke Oscillation angle eka kiyada?
447. Room Breeze ගැන අහන්නේ. oscillation කොහොමද?
448. Room Breeze வாங்க நினைக்கிறேன். oscillation எப்படி இருக்கும்?

**Expected evidence**  The stated noise level is 32 dB on low.

449. Room Breeze - What is the noise level on the lowest setting?
450. Room Breeze eke Low dammama noise level eka kiyada?
451. Room Breeze එකට අදාළ noise level විස්තර ටික එවන්න.
452. Room Breeze இன் noise level விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Front grille detaches for cleaning.

453. Room Breeze - Can I take the grille off to clean the blades?
454. Room Breeze eke Grille eka galawanna puluwanda?
455. Room Breeze එකේ grille ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
456. Room Breeze பற்றிய விளக்கத்தில் grille பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Remote control uses two AAA cells.

457. Room Breeze - What cells fit the remote?
458. Room Breeze eke Remote ekata AAA keeyak oneda?
459. Room Breeze ගන්න කලින් remote ගැන දැනගන්න ඕන.
460. Room Breeze வாங்கும் முன் remote பற்றி தெரிந்துகொள்ள வேண்டும்.

## Print Buddy

**Expected evidence**  Uses 57 mm thermal paper.

461. Print Buddy - Which paper width do I need?
462. Print Buddy eke Paper roll eka mm kiyada?
463. Print Buddy එකේ paper ගැන විස්තර කියන්න පුළුවන්ද?
464. Print Buddy இல் paper பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Thermal printing needs no ink.

465. Print Buddy - Do I need ink cartridges?
466. Print Buddy eke Ink cartridge danna oneda?
467. Print Buddy ගැන අහන්නේ. ink කොහොමද?
468. Print Buddy வாங்க நினைக்கிறேன். ink எப்படி இருக்கும்?

**Expected evidence**  Self-adhesive labels up to 50 mm wide are supported.

469. Print Buddy - What is the maximum width for labels?
470. Print Buddy eke Labels width eka kiyada?
471. Print Buddy එකට අදාළ labels විස්තර ටික එවන්න.
472. Print Buddy இன் labels விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The companion app requires Android 10 or newer.

473. Print Buddy - Which Android version does the app require?
474. Print Buddy eke App eka Android 9 walata weda da?
475. Print Buddy එකේ app ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
476. Print Buddy பற்றிய விளக்கத்தில் app பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Connection is via Bluetooth only.

477. Print Buddy - Can I use a USB connection?
478. Print Buddy eke Connection eka Bluetooth witharada?
479. Print Buddy ගන්න කලින් connection ගැන දැනගන්න ඕන.
480. Print Buddy வாங்கும் முன் connection பற்றி தெரிந்துகொள்ள வேண்டும்.

## Travel Kit

**Expected evidence**  Kit contents include three bottles and one funnel.

481. Travel Kit - What are the exact contents of the kit?
482. Travel Kit eke Kit eke contents monawada?
483. Travel Kit එකේ contents ගැන විස්තර කියන්න පුළුවන්ද?
484. Travel Kit இல் contents பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Wide openings allow easy refill.

485. Travel Kit - Can I refill each bottle myself?
486. Travel Kit eke Refill karanna puluwanda?
487. Travel Kit ගැන අහන්නේ. refill කොහොමද?
488. Travel Kit வாங்க நினைக்கிறேன். refill எப்படி இருக்கும்?

**Expected evidence**  Clear zip pouch supplied.

489. Travel Kit - Is there a pouch to carry them in?
490. Travel Kit eke Carry karanna pouch ekak enawada?
491. Travel Kit එකට අදාළ pouch විස්තර ටික එවන්න.
492. Travel Kit இன் pouch விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  Waterproof labels included for all bottles.

493. Travel Kit - Are the labels resistant to water?
494. Travel Kit eke Labels waterproof da?
495. Travel Kit එකේ labels ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
496. Travel Kit பற்றிய விளக்கத்தில் labels பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Each bottle size is 90 mL.

497. Travel Kit - What is the individual bottle size?
498. Travel Kit eke Thani bottle size eka ml kiyada?
499. Travel Kit ගන්න කලින් bottle size ගැන දැනගන්න ඕන.
500. Travel Kit வாங்கும் முன் bottle size பற்றி தெரிந்துகொள்ள வேண்டும்.

## Pet Mat

**Expected evidence**  The cover unzips for washing.

501. Pet Mat - Does the cover come off for cleaning?
502. Pet Mat eke Cover eka unzip karanna puluwanda?
503. Pet Mat එකේ cover ගැන විස්තර කියන්න පුළුවන්ද?
504. Pet Mat இல் cover பற்றிச் சொல்ல முடியுமா?

**Expected evidence**  Filling is recycled polyester fibre.

505. Pet Mat - What is used for the filling?
506. Pet Mat eke Filling eka mokakda?
507. Pet Mat ගැන අහන්නේ. filling කොහොමද?
508. Pet Mat வாங்க நினைக்கிறேன். filling எப்படி இருக்கும்?

**Expected evidence**  Non-slip bottom has rubber dots.

509. Pet Mat - Does the bottom have a grip surface?
510. Pet Mat eke Bottom eke rubber dots thiyenawada?
511. Pet Mat එකට අදාළ bottom විස්තර ටික එවන්න.
512. Pet Mat இன் bottom விவரங்களை அனுப்ப முடியுமா?

**Expected evidence**  The mat thickness is 4 cm.

513. Pet Mat - How thick is the mat at full thickness?
514. Pet Mat eke Thickness eka cm kiyada?
515. Pet Mat එකේ thickness ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?
516. Pet Mat பற்றிய விளக்கத்தில் thickness பற்றி என்ன சொல்லியிருக்கிறது?

**Expected evidence**  Air drying only, keep away from direct heat.

517. Pet Mat - Is tumble drying allowed?
518. Pet Mat eke Drying machine ekata danna puluwanda?
519. Pet Mat ගන්න කලින් drying ගැන දැනගන්න ඕන.
520. Pet Mat வாங்கும் முன் drying பற்றி தெரிந்துகொள்ள வேண்டும்.
