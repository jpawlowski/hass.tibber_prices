# Changelog

## [1.2.0-beta.3](https://github.com/jpawlowski/hass.tibber_prices/compare/v1.2.0-beta.2...v1.2.0-beta.3) (2027-01-01)


### 🎉 What's new

* **blueprints:** plan a single wash with or without the dryer ([#485](https://github.com/jpawlowski/hass.tibber_prices/issues/485)) ([fa3eb31](https://github.com/jpawlowski/hass.tibber_prices/commit/fa3eb315fa79719b46e4db8fcaf4dbb4770db685))
* **blueprints:** wait for tomorrow's prices before settling on a start ([#495](https://github.com/jpawlowski/hass.tibber_prices/issues/495)) ([e3a4231](https://github.com/jpawlowski/hass.tibber_prices/commit/e3a42312ab0e37142cdce64ed16e139f5f100545))


### 🐛 Fixed

* **blueprints:** keep the appliance plan notices true after a change ([c84206f](https://github.com/jpawlowski/hass.tibber_prices/commit/c84206f3055c87101a00f73d180b9a490b241f3d))
* **blueprints:** keep the warning about an unconfirmed appliance start ([4ed8e19](https://github.com/jpawlowski/hass.tibber_prices/commit/4ed8e19f06e99a8424f81cc9cf2d043c6b8912e7))
* **blueprints:** take an earliest start after midnight for the coming night ([#497](https://github.com/jpawlowski/hass.tibber_prices/issues/497)) ([4502a2b](https://github.com/jpawlowski/hass.tibber_prices/commit/4502a2bbdb63d0cf391706e23ca6f2be0884c46d))
* **cards:** show full times in the forecast card, so hours don't read as prices ([#494](https://github.com/jpawlowski/hass.tibber_prices/issues/494)) ([cd8c9f5](https://github.com/jpawlowski/hass.tibber_prices/commit/cd8c9f51fe011b972ab683797b3149097b5c153d))
* **cards:** show the difference in price where a percentage says nothing ([#496](https://github.com/jpawlowski/hass.tibber_prices/issues/496)) ([13cf919](https://github.com/jpawlowski/hass.tibber_prices/commit/13cf919f616e4262e58c1d3b68fec7c9a20553e3))
* **config-flow:** show every text of a dialog in the language of the user ([#498](https://github.com/jpawlowski/hass.tibber_prices/issues/498)) ([10da89b](https://github.com/jpawlowski/hass.tibber_prices/commit/10da89be08fee39cc861caf7e10f513572429a58))
* **coordinator:** stop asking Tibber for prices nobody can have published ([#487](https://github.com/jpawlowski/hass.tibber_prices/issues/487)) ([467a184](https://github.com/jpawlowski/hass.tibber_prices/commit/467a184440d48d695fb3694b27c2ac805cb2a783))

## [1.2.0-beta.2](https://github.com/jpawlowski/hass.tibber_prices/compare/v1.2.0-beta.1...v1.2.0-beta.2) (2026-12-30)


### 🎉 What's new

* **cards:** tell the energy card apart and say what helps when an editor cannot load ([#480](https://github.com/jpawlowski/hass.tibber_prices/issues/480)) ([4f835b6](https://github.com/jpawlowski/hass.tibber_prices/commit/4f835b6cc8bea1bcfa7e7d1932945ef665fafbb8))


### 🐛 Fixed

* **blueprints:** keep the smart boost through a reload and past a call that hangs ([#474](https://github.com/jpawlowski/hass.tibber_prices/issues/474)) ([574d661](https://github.com/jpawlowski/hass.tibber_prices/commit/574d66135a94559484358b778d5aec34d0198bd5))
* **cards:** name the earlier time that is almost as cheap when waiting pays ([#476](https://github.com/jpawlowski/hass.tibber_prices/issues/476)) ([b1b6eee](https://github.com/jpawlowski/hass.tibber_prices/commit/b1b6eee5e36ae259445e7bb72382aaae37e720ad))
* **coordinator:** calculate the periods with the settings restored after a restart ([aca8048](https://github.com/jpawlowski/hass.tibber_prices/commit/aca80486a72bbfce7b35ec6702b45f43250e5831))
* **coordinator:** keep looking for a renewed contract after the old one ended ([fc7ef30](https://github.com/jpawlowski/hass.tibber_prices/commit/fc7ef300176b5fe239f5b16ab7cdf6d081952cf1))
* **coordinator:** notice a home that is gone from the Tibber account ([ef3aa8d](https://github.com/jpawlowski/hass.tibber_prices/commit/ef3aa8d47d328c14a8721cdca44265c7178b8c45))
* **service-actions:** hold values from entities to the limits of the action ([5d4df6e](https://github.com/jpawlowski/hass.tibber_prices/commit/5d4df6e578c0e3218df4c70dddd2daabe764e6c5))
* **translations:** show the Norwegian text of the currency settings again ([cba8305](https://github.com/jpawlowski/hass.tibber_prices/commit/cba8305feea2d0577b89bec4b94321d1976e3a78))


### Maintenance

* release 1.2.0-beta.2 ([#482](https://github.com/jpawlowski/hass.tibber_prices/issues/482)) ([09b5fc1](https://github.com/jpawlowski/hass.tibber_prices/commit/09b5fc1ff7e9092c14a070ed74ed02882bf67112))

## [1.2.0-beta.1](https://github.com/jpawlowski/hass.tibber_prices/compare/v1.1.0...v1.2.0-beta.1) (2026-12-29)


### 🎉 What's new

* **binary-sensor:** show a better price just before a period and the day's average ([#460](https://github.com/jpawlowski/hass.tibber_prices/issues/460)) ([f32ef61](https://github.com/jpawlowski/hass.tibber_prices/commit/f32ef61f11aa1fbb20f6d91d950dda26f2d0ab36))
* **blueprints:** treat all devices of one person as one in the appliance blueprints ([#453](https://github.com/jpawlowski/hass.tibber_prices/issues/453)) ([2871166](https://github.com/jpawlowski/hass.tibber_prices/commit/2871166dd2327388df86712ce0e9ddd1922f5d4a))
* **sensor:** give every price rating sensor the attributes rating_id and rating_value ([#466](https://github.com/jpawlowski/hass.tibber_prices/issues/466)) ([e59d039](https://github.com/jpawlowski/hass.tibber_prices/commit/e59d039ab487c438e29b13e214483df7f4f32db7))


### 🐛 Fixed

* **api:** fetch long and older price ranges from Tibber completely ([#471](https://github.com/jpawlowski/hass.tibber_prices/issues/471)) ([f30471c](https://github.com/jpawlowski/hass.tibber_prices/commit/f30471c1195fb3bd352b143fc9c7e2c63a4d23f9))
* **blueprints:** let the heat pump blueprints read the price level and boost while cheap ([#457](https://github.com/jpawlowski/hass.tibber_prices/issues/457)) ([b099216](https://github.com/jpawlowski/hass.tibber_prices/commit/b099216c77a33cf367b8d0a246338063c3af8632))
* **blueprints:** stop the smart boost from reporting a start or end that never was ([#462](https://github.com/jpawlowski/hass.tibber_prices/issues/462)) ([6d3a708](https://github.com/jpawlowski/hass.tibber_prices/commit/6d3a708e3ad9063fa62f55a5846c445843dde16b))
* **cards:** keep the forecast card drawn when energy prices are missing ([#452](https://github.com/jpawlowski/hass.tibber_prices/issues/452)) ([dcbebd1](https://github.com/jpawlowski/hass.tibber_prices/commit/dcbebd13056d3d6f645f0c95791a227e9e8cd056))
* **coordinator:** fill the last hour of the days after the clocks go back ([#463](https://github.com/jpawlowski/hass.tibber_prices/issues/463)) ([78f98bd](https://github.com/jpawlowski/hass.tibber_prices/commit/78f98bdcc19535631b4a839489aa2539138c8edc))
* **coordinator:** return every interval of a long price range ([#459](https://github.com/jpawlowski/hass.tibber_prices/issues/459)) ([535d892](https://github.com/jpawlowski/hass.tibber_prices/commit/535d8924d396a17477987674378186b5844b776e))
* **coordinator:** smooth large price spikes that cut a period in two ([#465](https://github.com/jpawlowski/hass.tibber_prices/issues/465)) ([471ceab](https://github.com/jpawlowski/hass.tibber_prices/commit/471ceab5a83dd74d2c6e172b03c7452ad1eacabf))
* **sensor:** calculate trends and ages in real time when the clocks change ([#470](https://github.com/jpawlowski/hass.tibber_prices/issues/470)) ([135824e](https://github.com/jpawlowski/hass.tibber_prices/commit/135824e34a51f6eb5e978d7dc7a0581d6014ea2a))
* **sensor:** report a day with a constant price as one flat phase ([#451](https://github.com/jpawlowski/hass.tibber_prices/issues/451)) ([9c2e8b7](https://github.com/jpawlowski/hass.tibber_prices/commit/9c2e8b703a57e7da6c8d31b9c3e5cb7279647a47))
* **sensor:** report the period right after the running one as next start ([#449](https://github.com/jpawlowski/hass.tibber_prices/issues/449)) ([a3d6a23](https://github.com/jpawlowski/hass.tibber_prices/commit/a3d6a23ee08dc222cd4cf95bd97624c3008dd030))
* **sensor:** report the timing sensors' minute attributes in minutes ([#450](https://github.com/jpawlowski/hass.tibber_prices/issues/450)) ([3309f65](https://github.com/jpawlowski/hass.tibber_prices/commit/3309f65ef915667bf9450cefb4337a6803919608))
* **sensor:** show unknown instead of 0 minutes when no period is coming ([#464](https://github.com/jpawlowski/hass.tibber_prices/issues/464)) ([c0084a1](https://github.com/jpawlowski/hass.tibber_prices/commit/c0084a17e39ce34e0212b988881e235fc5016ad0))
* **service-actions:** measure the distance of a block by its power profile ([#468](https://github.com/jpawlowski/hass.tibber_prices/issues/468)) ([de65c2e](https://github.com/jpawlowski/hass.tibber_prices/commit/de65c2ea18456900cfdd313a9fececc07a31a1ff))
* **service-actions:** report the real price of a smoothed outlier ([#461](https://github.com/jpawlowski/hass.tibber_prices/issues/461)) ([eb0f4f2](https://github.com/jpawlowski/hass.tibber_prices/commit/eb0f4f2c94e7bd240e6c436c361abdd48bd0858f))
* **service-actions:** search by real prices unless smoothing is asked for ([#469](https://github.com/jpawlowski/hass.tibber_prices/issues/469)) ([496dcdb](https://github.com/jpawlowski/hass.tibber_prices/commit/496dcdbc3ced31bf97ce25eca7b3a02ba74266a0))
* **translations:** correct help texts that contradict what the sensors do ([#455](https://github.com/jpawlowski/hass.tibber_prices/issues/455)) ([5470144](https://github.com/jpawlowski/hass.tibber_prices/commit/54701442cd8cb5f5d8d52ed808bb40c424719069))
* **translations:** use real state values in tips and describe the trend thresholds correctly ([#458](https://github.com/jpawlowski/hass.tibber_prices/issues/458)) ([71d8b02](https://github.com/jpawlowski/hass.tibber_prices/commit/71d8b02e6668cfedc3fc05bb3825219da70a32b7))


### Maintenance

* release 1.2.0-beta.1 ([#472](https://github.com/jpawlowski/hass.tibber_prices/issues/472)) ([189cc7e](https://github.com/jpawlowski/hass.tibber_prices/commit/189cc7e3706a20a21706d6bf004aba7042c1086d))

## [1.1.0](https://github.com/jpawlowski/hass.tibber_prices/compare/v1.1.0-beta.2...v1.1.0) (2026-12-29)


### Maintenance

* release 1.1.0 ([#446](https://github.com/jpawlowski/hass.tibber_prices/issues/446)) ([a2bdc14](https://github.com/jpawlowski/hass.tibber_prices/commit/a2bdc14f7ee9a9aa99528235a142de64d98ee8eb))

## [1.1.0-beta.2](https://github.com/jpawlowski/hass.tibber_prices/compare/v1.1.0-beta.1...v1.1.0-beta.2) (2026-12-26)


### 🎉 What's new

* **blueprints:** ask for a 255-character memory helper ([#435](https://github.com/jpawlowski/hass.tibber_prices/issues/435)) ([fb021b9](https://github.com/jpawlowski/hass.tibber_prices/commit/fb021b941f5dd9706afca95f90aff1579b1a10da))
* **blueprints:** dishwasher unload reminders, household phones, start by hand ([#419](https://github.com/jpawlowski/hass.tibber_prices/issues/419)) ([d16ed4f](https://github.com/jpawlowski/hass.tibber_prices/commit/d16ed4f9095af909eed79da9dabeacc8489cf19b))
* **blueprints:** learn the duration and remember a dropped delayed start ([#434](https://github.com/jpawlowski/hass.tibber_prices/issues/434)) ([27e0ce6](https://github.com/jpawlowski/hass.tibber_prices/commit/27e0ce6fbdd9eb1a46d6a8f9506eea2de4fa1bb9))
* **blueprints:** report a dropped delayed start and an assumed duration ([#432](https://github.com/jpawlowski/hass.tibber_prices/issues/432)) ([ff58c4d](https://github.com/jpawlowski/hass.tibber_prices/commit/ff58c4d90f8fdcb83185969136d82dded0eadf78))


### 🐛 Fixed

* **coordinator:** count a period towards min_periods only on its start day ([#423](https://github.com/jpawlowski/hass.tibber_prices/issues/423)) ([d234cf4](https://github.com/jpawlowski/hass.tibber_prices/commit/d234cf41b6f05e5529806be3abd31c73d0562144))
* **coordinator:** keep a day's own night valley out of the overnight cross-day check ([#422](https://github.com/jpawlowski/hass.tibber_prices/issues/422)) ([5fcaab0](https://github.com/jpawlowski/hass.tibber_prices/commit/5fcaab0ea04b731cdb5c5c65741ba387ae0be1ae))
* **frontend:** keep the hour arrows pointing the way the price went ([#420](https://github.com/jpawlowski/hass.tibber_prices/issues/420)) ([d523899](https://github.com/jpawlowski/hass.tibber_prices/commit/d523899244187185bfe6f306d78e42fd2afdd8ab))


### Maintenance

* release 1.1.0-beta.2 ([#424](https://github.com/jpawlowski/hass.tibber_prices/issues/424)) ([03bc909](https://github.com/jpawlowski/hass.tibber_prices/commit/03bc9096eff38967433cc88fbe11b34677d41be8))

## [1.1.0-beta.1](https://github.com/jpawlowski/hass.tibber_prices/compare/v1.0.0...v1.1.0-beta.1) (2026-12-19)


### ⚠ BREAKING CHANGES

* **blueprints:** the older appliance blueprints and the Notify Residents script are no longer shipped and cannot be imported or re-imported; copies already imported keep working, so move their automations to the appliance blueprint of your integration.

### 🎉 What's new

* **blueprints:** one appliance blueprint per integration, installed on request ([e1e9369](https://github.com/jpawlowski/hass.tibber_prices/commit/e1e93695b78d8fea9de73763a70ee569630d907e))
* **cards:** rank, day-before curve, theme colors and shared cursors ([#392](https://github.com/jpawlowski/hass.tibber_prices/issues/392)) ([ed18aae](https://github.com/jpawlowski/hass.tibber_prices/commit/ed18aae70f55dff6b0f345d47df11022e7f366de))
* **cards:** show the home's days and add a clock option ([#402](https://github.com/jpawlowski/hass.tibber_prices/issues/402)) ([2eb7629](https://github.com/jpawlowski/hass.tibber_prices/commit/2eb7629376d8827a2369913e042a39233037f61b))
* **service-actions:** compare block results with starting now ([#388](https://github.com/jpawlowski/hass.tibber_prices/issues/388)) ([d5fbef1](https://github.com/jpawlowski/hass.tibber_prices/commit/d5fbef1e6322170f011fa5f6a5d7ddd64f8c0838))
* **service-actions:** rebuild the ApexCharts generator for ApexCharts Card 3 ([6d882cf](https://github.com/jpawlowski/hass.tibber_prices/commit/6d882cfd71d1a2489a91be4254d4b0e41cb07188))


### 🐛 Fixed

* **blueprints:** show the price unit once in appliance notifications ([#389](https://github.com/jpawlowski/hass.tibber_prices/issues/389)) ([c78344c](https://github.com/jpawlowski/hass.tibber_prices/commit/c78344c5700ba0d7e44ff6deea367c8e291140ce))
* **coordinator:** cut the days on the home's timezone ([#397](https://github.com/jpawlowski/hass.tibber_prices/issues/397)) ([71fa0ca](https://github.com/jpawlowski/hass.tibber_prices/commit/71fa0ca155966763814297726c9efa30554eac94))
* count rolling windows and horizons in real hours through the repeated hour ([#407](https://github.com/jpawlowski/hass.tibber_prices/issues/407)) ([f843a87](https://github.com/jpawlowski/hass.tibber_prices/commit/f843a87b607a0f3074524d474e189c4f73403af0))
* **service-actions:** show the price levels in get_apexcharts_yaml charts of a view ([6d882cf](https://github.com/jpawlowski/hass.tibber_prices/commit/6d882cfd71d1a2489a91be4254d4b0e41cb07188))
* step and compare times in UTC through the repeated hour in periods and price windows ([#401](https://github.com/jpawlowski/hass.tibber_prices/issues/401)) ([4433205](https://github.com/jpawlowski/hass.tibber_prices/commit/443320577bfa7e0221cf736131f22629c4afd823))
* **translations:** stop calling ApexCharts Card unmaintained and require 3.0.0 ([#385](https://github.com/jpawlowski/hass.tibber_prices/issues/385)) ([5e2c68d](https://github.com/jpawlowski/hass.tibber_prices/commit/5e2c68d17cf4e07ba1922ab21a80f676aac1083f))


### Maintenance

* release 1.1.0-beta.1 ([#418](https://github.com/jpawlowski/hass.tibber_prices/issues/418)) ([c51db61](https://github.com/jpawlowski/hass.tibber_prices/commit/c51db61b661fc28722539575a81de3e3aab103af))
* set the next release to 1.1.0 ([#405](https://github.com/jpawlowski/hass.tibber_prices/issues/405)) ([7c12c69](https://github.com/jpawlowski/hass.tibber_prices/commit/7c12c693fe16f6c29c88ca8a5bf029665654381c))

## [1.0.0](https://github.com/jpawlowski/hass.tibber_prices/compare/v0.40.0...v1.0.0) (2026-12-12)


### ⚠ BREAKING CHANGES

* **binary_sensor:** relaxation_active, flat_days_detected and relaxation_incomplete are now always present, so a template that checks whether they are defined always finds them; check their value instead.

### 🎉 What's new

* **binary_sensor:** always show the period relaxation and flat-day attributes ([503737c](https://github.com/jpawlowski/hass.tibber_prices/commit/503737c1d931538090e007010befe20c7171bb54))
* **cards:** add price_decimals to the chart card for the prices in its head and on its curve ([#298](https://github.com/jpawlowski/hass.tibber_prices/issues/298)) ([87037c1](https://github.com/jpawlowski/hass.tibber_prices/commit/87037c17764750d7f1593cca5fe96f1a1c928a57)), closes [#293](https://github.com/jpawlowski/hass.tibber_prices/issues/293)
* **cards:** offer a reload when an update left a page with old cards ([#281](https://github.com/jpawlowski/hass.tibber_prices/issues/281)) ([0f00a56](https://github.com/jpawlowski/hass.tibber_prices/commit/0f00a56c1a531e567e6ec215e76c95031409f290))
* **coordinator:** log an unreachable Tibber at info instead of error ([be390d2](https://github.com/jpawlowski/hass.tibber_prices/commit/be390d2bc4656d6989d370a9330a2641235acf5b))
* deprecate the chart_export block in configuration.yaml in favor of the get_chartdata action ([00a6fd3](https://github.com/jpawlowski/hass.tibber_prices/commit/00a6fd30299a9e61bd1d8499ae958d19ec57735f))
* **entity:** show time-travel views as reached through their home device ([#336](https://github.com/jpawlowski/hass.tibber_prices/issues/336)) ([d11fa36](https://github.com/jpawlowski/hass.tibber_prices/commit/d11fa36b8e17bb9bd350b23280a848771bc55b3a))
* **manifest:** list the integration as a cloud service in Home Assistant ([00a6fd3](https://github.com/jpawlowski/hass.tibber_prices/commit/00a6fd30299a9e61bd1d8499ae958d19ec57735f))
* require Home Assistant 2026.12 or newer ([cfb04dc](https://github.com/jpawlowski/hass.tibber_prices/commit/cfb04dca2bb78053fd2136a996d1d889156e2cf1))
* **service-actions:** mark the scheduling actions as stable ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))


### 🐛 Fixed

* **api:** keep home IDs, names and addresses out of debug logs ([bfee720](https://github.com/jpawlowski/hass.tibber_prices/commit/bfee720ac309bc8313b972fe9666e04656182b39))
* **cards:** keep the cards usable in WebViews without container queries ([#348](https://github.com/jpawlowski/hass.tibber_prices/issues/348)) ([ea27060](https://github.com/jpawlowski/hass.tibber_prices/commit/ea2706065e893592c9c5e4e4f428b4fb34203fb6))
* **config-flow:** pick the display unit of the home's currency when resetting the options ([00a6fd3](https://github.com/jpawlowski/hass.tibber_prices/commit/00a6fd30299a9e61bd1d8499ae958d19ec57735f))
* **config-flow:** reauthenticate a home without asking for the homes of other accounts ([#342](https://github.com/jpawlowski/hass.tibber_prices/issues/342)) ([f7939b1](https://github.com/jpawlowski/hass.tibber_prices/commit/f7939b18ceefa87cd2a983da75ac597aca2cc0d4))
* **config-flow:** show an error instead of failing on an unexpected problem ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))
* **config-flow:** tell rate limits and Tibber errors apart from a lost connection ([#381](https://github.com/jpawlowski/hass.tibber_prices/issues/381)) ([7da4b59](https://github.com/jpawlowski/hass.tibber_prices/commit/7da4b598d365ca86f5d4caf18e62151c9cda44a1))
* **coordinator:** ask for a new token when Tibber rejects it on the first setup ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))
* **coordinator:** grow a period during relaxation only by intervals close to its price, however the candidates overlap it ([#368](https://github.com/jpawlowski/hass.tibber_prices/issues/368)) ([6262678](https://github.com/jpawlowski/hass.tibber_prices/commit/6262678ce2bef07c201724f5af93ec547ee31bb1))
* **coordinator:** keep extended periods from overlapping each other ([#364](https://github.com/jpawlowski/hass.tibber_prices/issues/364)) ([e2468d6](https://github.com/jpawlowski/hass.tibber_prices/commit/e2468d6fe3c89a76e0107889fb6c71d26e1d9e55))
* **coordinator:** keep the home's address, account data and full ID out of the logs ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))
* **coordinator:** let gap tolerance bridge intervals just outside flex ([#363](https://github.com/jpawlowski/hass.tibber_prices/issues/363)) ([cefc5a0](https://github.com/jpawlowski/hass.tibber_prices/commit/cefc5a00b7df215d2b6558b3a4aa454f78ce70c7))
* **coordinator:** smooth period outliers only against the period's direction ([#362](https://github.com/jpawlowski/hass.tibber_prices/issues/362)) ([4e2fa9f](https://github.com/jpawlowski/hass.tibber_prices/commit/4e2fa9f84effe59e1706ab4a2a70f920934065c3))
* **coordinator:** take a grown period's relaxation attributes from its larger part, not from the piece added last ([#367](https://github.com/jpawlowski/hass.tibber_prices/issues/367)) ([6262678](https://github.com/jpawlowski/hass.tibber_prices/commit/6262678ce2bef07c201724f5af93ec547ee31bb1))
* **coordinator:** treat tomorrow's prices as available only once the whole day is there ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))
* **number:** name the data source on the runtime setting entities too ([#337](https://github.com/jpawlowski/hass.tibber_prices/issues/337)) ([8b1bbe7](https://github.com/jpawlowski/hass.tibber_prices/commit/8b1bbe7219ad382b5b14997a48eb00adefe0ba69))
* read a single value in the chart_export block as one value instead of single letters ([00a6fd3](https://github.com/jpawlowski/hass.tibber_prices/commit/00a6fd30299a9e61bd1d8499ae958d19ec57735f))
* **repairs:** keep repair issues across restarts and reloads ([#339](https://github.com/jpawlowski/hass.tibber_prices/issues/339)) ([9925c77](https://github.com/jpawlowski/hass.tibber_prices/commit/9925c77fa24cc677a19be942210bf122e59e5cc6))
* **sensor:** show a time-travel view's own data in its chart sensors ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))
* **service-actions:** answer the scheduling actions in the currency of the home instead of always EUR ([00a6fd3](https://github.com/jpawlowski/hass.tibber_prices/commit/00a6fd30299a9e61bd1d8499ae958d19ec57735f))
* **service-actions:** keep the user data that refresh_user_data fetched instead of overwriting it with the older copy ([bfee720](https://github.com/jpawlowski/hass.tibber_prices/commit/bfee720ac309bc8313b972fe9666e04656182b39))
* **service-actions:** pick the home among loaded entries only ([#341](https://github.com/jpawlowski/hass.tibber_prices/issues/341)) ([258b433](https://github.com/jpawlowski/hass.tibber_prices/commit/258b43347e5e2301e5b3b8b9167ede7df8883e82))
* **service-actions:** reject devices of other integrations as a view ([#338](https://github.com/jpawlowski/hass.tibber_prices/issues/338)) ([365504d](https://github.com/jpawlowski/hass.tibber_prices/commit/365504dd44566cf8ce18517c53970cd728283129))
* **service-actions:** start reauth when an action meets a rejected token ([21c50ec](https://github.com/jpawlowski/hass.tibber_prices/commit/21c50ec91d1b917b7b8f076eb2558345444cb826))
* stop an entry without a home instead of asking for a new token ([#340](https://github.com/jpawlowski/hass.tibber_prices/issues/340)) ([87c93fd](https://github.com/jpawlowski/hass.tibber_prices/commit/87c93fda98b5d7548fe4d2a1f68478ee0be219e5))
* **translations:** stop recommending the archived ApexCharts Card ([#334](https://github.com/jpawlowski/hass.tibber_prices/issues/334)) ([581f06a](https://github.com/jpawlowski/hass.tibber_prices/commit/581f06a5ab5b286e8afad010220f1ab172bf3a36)), closes [#332](https://github.com/jpawlowski/hass.tibber_prices/issues/332)
* **translations:** translate token errors and explain every setup field ([#343](https://github.com/jpawlowski/hass.tibber_prices/issues/343)) ([bdd030f](https://github.com/jpawlowski/hass.tibber_prices/commit/bdd030fe4877d2440c1c908e1f507d709b56dad1))


### ⚡ More reliable

* **api:** wait as long as Tibber asks after a rate limit instead of retrying requests within one update ([bfee720](https://github.com/jpawlowski/hass.tibber_prices/commit/bfee720ac309bc8313b972fe9666e04656182b39))
* **cards:** load the dashboard cards gzip-compressed ([#278](https://github.com/jpawlowski/hass.tibber_prices/issues/278)) ([4e1d93e](https://github.com/jpawlowski/hass.tibber_prices/commit/4e1d93ebeb27643db6539d6656f4063893f7d1e6))


### 📦 Updated dependencies

* **deps:** bump @swc/html from 1.15.43 to 1.16.22 in /docs/user ([#325](https://github.com/jpawlowski/hass.tibber_prices/issues/325)) ([0e6875f](https://github.com/jpawlowski/hass.tibber_prices/commit/0e6875f9c736a0504a10e7cb0e6da9dad638955a))
* **deps:** bump baseline-browser-mapping from 2.10.42 to 2.11.41 in /docs/user ([#327](https://github.com/jpawlowski/hass.tibber_prices/issues/327)) ([05def2a](https://github.com/jpawlowski/hass.tibber_prices/commit/05def2ab2dedcaf6a9eca420cb4d69d4b82ede84))
* **deps:** bump body-parser from 1.20.4 to 1.20.9 in /docs/user ([#313](https://github.com/jpawlowski/hass.tibber_prices/issues/313)) ([6931ab6](https://github.com/jpawlowski/hass.tibber_prices/commit/6931ab6b8f87ff05c4c9c3930dc9d44b626cbd17))
* **deps:** bump brace-expansion from 1.1.12 to 1.1.22 in /docs/user ([#320](https://github.com/jpawlowski/hass.tibber_prices/issues/320)) ([6d7f85f](https://github.com/jpawlowski/hass.tibber_prices/commit/6d7f85f14883b5be12fb68d3a055b781bd64141a))
* **deps:** bump browserslist from 4.28.5 to 4.29.6 in /docs/user ([#321](https://github.com/jpawlowski/hass.tibber_prices/issues/321)) ([29e5d26](https://github.com/jpawlowski/hass.tibber_prices/commit/29e5d26be98dacee3a45e96b6ff4125177fb706f))
* **deps:** bump compression from 1.8.1 to 1.8.2 in /docs/user ([#317](https://github.com/jpawlowski/hass.tibber_prices/issues/317)) ([717c96a](https://github.com/jpawlowski/hass.tibber_prices/commit/717c96aae1b07246e8bbc644b3982db83213c25d))
* **deps:** bump cross-spawn from 7.0.6 to 7.1.2 in /docs/user ([#331](https://github.com/jpawlowski/hass.tibber_prices/issues/331)) ([b44a968](https://github.com/jpawlowski/hass.tibber_prices/commit/b44a968d66967fbb56be99dab72bfb885788dcb0))
* **deps:** bump dompurify from 3.3.0 to 3.5.0 in /docs/user ([#306](https://github.com/jpawlowski/hass.tibber_prices/issues/306)) ([8ed2f98](https://github.com/jpawlowski/hass.tibber_prices/commit/8ed2f989ac5dcd08bffdc9453bda59237679f620))
* **deps:** bump fast-uri from 3.1.0 to 3.1.9 in /docs/user ([#315](https://github.com/jpawlowski/hass.tibber_prices/issues/315)) ([b3fd05f](https://github.com/jpawlowski/hass.tibber_prices/commit/b3fd05f16f973fd75314b986fecb25c891cdd39f))
* **deps:** bump image-size from 2.0.2 to 2.3.0 in /docs/user ([#319](https://github.com/jpawlowski/hass.tibber_prices/issues/319)) ([8936bdb](https://github.com/jpawlowski/hass.tibber_prices/commit/8936bdba648de8748d6667801af06c3055ee6da2))
* **deps:** bump joi from 17.13.3 to 17.13.9 in /docs/user ([#305](https://github.com/jpawlowski/hass.tibber_prices/issues/305)) ([c0135b2](https://github.com/jpawlowski/hass.tibber_prices/commit/c0135b23c7dc8c4b07095bf1835352b5ad39673d))
* **deps:** bump js-yaml from 4.1.1 to 4.3.2 in /docs/user ([#323](https://github.com/jpawlowski/hass.tibber_prices/issues/323)) ([06be63f](https://github.com/jpawlowski/hass.tibber_prices/commit/06be63f1357f6fe9c6fa57d6341e67da251c3487))
* **deps:** bump launch-editor from 2.12.0 to 2.14.2 in /docs/user ([#312](https://github.com/jpawlowski/hass.tibber_prices/issues/312)) ([f314a65](https://github.com/jpawlowski/hass.tibber_prices/commit/f314a65d90c460a476ac79da8bbaff72cb726fc4))
* **deps:** bump nanoid from 3.3.11 to 3.3.20 in /docs/user ([#326](https://github.com/jpawlowski/hass.tibber_prices/issues/326)) ([fa20d56](https://github.com/jpawlowski/hass.tibber_prices/commit/fa20d56669e29e3ff3b11d44bab822fdfecc31a1))
* **deps:** bump postcss from 8.5.8 to 8.5.34 in /docs/user ([#322](https://github.com/jpawlowski/hass.tibber_prices/issues/322)) ([94df8f3](https://github.com/jpawlowski/hass.tibber_prices/commit/94df8f3a171b2394f94e35244b946e423a4f5c19))
* **deps:** bump postcss-selector-parser from 7.1.4 to 7.2.1 in /docs/user ([#310](https://github.com/jpawlowski/hass.tibber_prices/issues/310)) ([54a5d89](https://github.com/jpawlowski/hass.tibber_prices/commit/54a5d899061d072bd75abb66505d62be648bdd83))
* **deps:** bump proxy-addr from 2.0.7 to 2.0.8 in /docs/user ([#318](https://github.com/jpawlowski/hass.tibber_prices/issues/318)) ([17a5185](https://github.com/jpawlowski/hass.tibber_prices/commit/17a51856dc731c72a73a888e32c04169ed19f664))
* **deps:** bump source-map-js from 1.2.1 to 1.3.0 in /docs/user ([#316](https://github.com/jpawlowski/hass.tibber_prices/issues/316)) ([8e9c06d](https://github.com/jpawlowski/hass.tibber_prices/commit/8e9c06d0606e631c770cd1ee960c1bf05cb31ed8))
* **deps:** bump svgo from 3.3.3 to 3.3.5 in /docs/user ([#309](https://github.com/jpawlowski/hass.tibber_prices/issues/309)) ([8c98d68](https://github.com/jpawlowski/hass.tibber_prices/commit/8c98d689a112a7cbe0255ca916e59041cad1b916))
* **deps:** bump webpack-dev-middleware from 7.4.5 to 7.4.6 in /docs/user ([#307](https://github.com/jpawlowski/hass.tibber_prices/issues/307)) ([dd23289](https://github.com/jpawlowski/hass.tibber_prices/commit/dd23289f8dae9dba52dedcfc0ccd3f83ad9d4945))
* **deps:** bump webpack-dev-server from 5.2.2 to 5.2.7 in /docs/user ([#324](https://github.com/jpawlowski/hass.tibber_prices/issues/324)) ([8b87010](https://github.com/jpawlowski/hass.tibber_prices/commit/8b87010f7afab97d544b44b71f9f977438b0c48f))

## [0.40.0](https://github.com/jpawlowski/hass.tibber_prices/compare/v0.39.1...v0.40.0) (2026-11-22)

### ⚠️ Before You Update: Some Attribute Names Change

- **Attributes that ended in `_%` now end in `_percent`**, for example `rating_difference_%` → `rating_difference_percent`. They belong to the best and peak price period sensors and to the trend, rating and volatility sensors.

**What this means for you:** If a template, automation or dashboard card reads one of these attributes, change the name. After the update, a notice in **Settings → Repairs** lists every renamed attribute.

### 🎉 What's New

- **Attribute names in your language.** The more-info dialog now shows attribute names translated into English, German, Norwegian, Dutch and Swedish instead of the technical key, for example "Difference from daily maximum (%)". The dialog sorts attributes by their displayed name, so the order differs per language.

### 🐛 Fixed

- **Diagnostics files no longer contain personal data.** The home's address, coordinates, home ID, names and account email are removed from the diagnostics download, so you can attach it to a public issue.
- **The connection sensor and the chart export show readable attribute names** instead of raw keys.
- **The chart export no longer fills the database.** Its full result was stored in the history; now only the attributes it declares are kept, and unknown attributes of other entities aren't stored either.
- **The attribute rename notice reads fully in your language.** Its hint about the rating sensors was still in English in the German, Norwegian, Dutch and Swedish texts.

### ⚡ More Reliable

- **The Home Assistant database grows more slowly.** Attributes that repeat the state or can be recalculated from the recorded prices are no longer kept in the history, for example the trend percentages, next-hours averages, volatility statistics and timing minutes. The states and the main numbers stay in the history, and rows already stored are unchanged.
