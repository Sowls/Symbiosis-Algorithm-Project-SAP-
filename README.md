# Symbiosis Algorithm Trading (V10.0)
### Laboratoire Quantitatif Multi-Agents, Machine Learning Triple-Barrier & Intelligence en Essaim

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)
![Scikit-Learn](https://img.shields.io/badge/ML-Triple--Barrier_GB-orange?logo=scikit-learn&logoColor=white)
![CCXT](https://img.shields.io/badge/Markets-20_Global_Assets-success)
![Finnhub](https://img.shields.io/badge/SEC_Filings-Direct_Form_4-1abc9c)
![Discord](https://img.shields.io/badge/Interface-Discord.py-5865F2?logo=discord&logoColor=white)
![Status](https://img.shields.io/badge/Version-10.0_(Hybrid_5m%2F15m)-purple)

**Symbiosis Algorithm Trading** est un laboratoire de recherche quantitative automatisé qui fait s'affronter en temps réel **100 robots de trading autonomes** sur **20 marchés mondiaux à très fort volume** :
* **Actions US Mega-Cap (NYSE / NASDAQ) :** NVIDIA, Tesla, Apple, Microsoft, Amazon, Meta, Alphabet, AMD, Palantir, Coinbase et Broadcom.
* **Indices Boursiers Américains :** S&P 500 (`SPY`) et Nasdaq 100 (`QQQ`).
* **Matières Premières Stratégiques :** Or, Argent, Pétrole WTI et Platine.
* **Crypto-Actifs Majeurs (24/7) :** Bitcoin, Ethereum et Solana.

Plutôt que de chercher un hypothétique « indicateur infaillible », ce projet étudie les marchés financiers sous l'angle de la **sélection naturelle**, de la **théorie des jeux** et de l'**intelligence en essaim (*Swarm Intelligence*)**.

---

## Genèse & Philosophie Scientifique

Ce projet a vu le jour en **2024** dans le cadre d'un travail de recherche académique en classe préparatoire (TIPE). L'objectif initial était de répondre à une question simple : *une intelligence artificielle peut-elle surclasser un trader expérimenté ?*

Les premières expérimentations ont rapidement mis en évidence trois réalités fondamentales que la majorité des scripts de trading amateurs ignorent :
1. **L'illusion du Backtest sans friction :** Une stratégie qui affiche 60 % de réussite théorique s'effondre en conditions réelles dès qu'on lui applique le *spread*, le *slippage*, les frais d'exécution (*Maker/Taker*) et le coût de financement journalier (*Funding Rate*) liés à l'effet de levier.
2. **L'obsolescence des stratégies statiques :** Un algorithme paramétré pour suivre les tendances excelle lors des grandes impulsions directionnelles, mais détruit son capital dès que le marché entre en phase de consolidation horizontale (*Range*).
3. **La supériorité du consensus sur l'individu :** Pris isolément, un indicateur technique (RSI, MACD, Ichimoku), un modèle de Machine Learning ou un flux d'actualités génère énormément de faux signaux. En revanche, lorsque des agents aux logiques radicalement différentes convergent au même instant, le bruit statistique s'efface au profit d'un signal à haute valeur ajoutée (*Alpha*).

C'est pour modéliser et vérifier empiriquement ces trois lois que **Symbiosis** a été conçu : un écosystème vivant, fonctionnant 24h/24 et 7j/7 dans des conditions de friction ultra-réalistes, où chaque décision algorithmique est confrontée à des **groupes de contrôle scientifiques** (un bot purement aléatoire, un acheteur perpétuel et un vendeur perpétuel).

---

## Architecture V10.0 : Duel Hybride `5m` vs `15m/1h` & Multi-Marchés

Toutes les **10 minutes** (complétées par un **Gardien haute réactivité toutes les 2 minutes** pour le suivi exact des `High/Low` sur les positions ouvertes), le moteur central analyse en parallèle l'ensemble des marchés ouverts selon quatre piliers quantitatifs :

* **Laboratoire Hybride Multi-Horizons (`SCALP_5M` vs `SWING_15M` vs `HYBRID`) :** Chaque actif est évalué simultanément sur **5 minutes**, **15 minutes** et **1 heure** (EMA 50/200 + Force Relative face au S&P 500). Une cohorte de bots opère en scalping `5m`, une seconde en swing intraday `15m/1h`, tandis qu'une troisième cohorte **Hybride** sélectionne dynamiquement pour chaque entreprise ou actif l'horizon temporel statistiquement le plus rentable (ex. privilégier le `15m/1h` sur NVIDIA et le `5m` sur Apple ou Solana).
* **Scrutation Directe des Initiés & Baleines (`InsiderEngine`) :** Inspection automatisée des formulaires officiels **SEC Form 4** directement sur les entreprises américaines cotées (`NVDA`, `TSLA`, `AAPL`, `MSFT`, etc. : achats sur fonds propres `Code P` vs ventes `Code S` et indice `MSPR`), couplée au déséquilibre du carnet d'ordres (*Orderbook Imbalance*) sur les crypto-actifs.
* **Machine Learning Triple-Barrier sans Data Leakage (`Scikit-Learn`) :** Jusqu'à **40 modèles `GradientBoostingClassifier`** (`5M` et `15M` sur les 20 actifs), entraînés avec labellisation *Triple-Barrier* (vérifiant si la barrière de gain est atteinte avant le Stop-Loss), séparation temporelle purgée (*Embargo Split*) et validation stricte par *Profit Factor* hors-échantillon ($\text{OOS PF} \ge 1,02$).
* **Sentiment Lexical de l'Actualité (`NLP VADER` & `Finnhub / RSS`) :** Analyse sémantique mise en cache des dépêches financières spécifiques à chaque action, indice, matière première et crypto-monnaie.

---

## Les 7 Familles d'Agents (100 Bots)

Chaque agent dispose d'un capital initial virtuel de $300\,\$$ et appartient à l'une des 7 grandes familles évolutives :

| Famille | Quota | Rôle dans le Laboratoire & Logique Quantitative V10.0 |
| :--- | :---: | :--- |
| **1. Confirmation (`_Confirm`)** | 22 | **Chasseurs de flux directionnels.** Inclut la Force Relative face au S&P 500 (`WallStreet_RelStrength`), l'*Opening Range Breakout* (`ORB`), les spécialistes du *Pullback* multi-timeframe, du *Squeeze* certifié par le volume, des *Killzones* horaires (Londres/Wall Street) et des flux d'initiés SEC (**`_Insider`**). |
| **2. Retournement (`_Retourn`)** | 18 | **Exploitation des excès statistiques protégée par filtre ADX.** Jouent le retour au VWAP, les divergences Prix/Volume OBV et les chasses à la liquidité (**`_StopHunt`**), avec interdiction stricte de shorter ou d'acheter à contre-courant d'une tendance macro violente ($\text{ADX} \ge 28$). |
| **3. Caméléons (`_Cameleon`)** | 15 | **Agents polymorphes.** Basculent automatiquement entre leurs pondérations *Confirmation* ($\text{ADX} \ge 25$) et *Retournement* ($\text{ADX} < 25$) sans auto-annulation interne, et arbitrent dynamiquement entre horizons `5m` et `15m`. |
| **4. Machine Learning (`_ML`)** | 15 | **Agents prédictifs multi-horizons.** Pilotés par les modèles *Triple-Barrier* `5M` et `15M` validés hors-échantillon, hybrides avec le volume, l'ORB, la force relative ou les déclarations SEC. |
| **5. Auto-Adaptatifs (`_RL`)** | 15 | **Apprentissage par renforcement sur R-Multiple.** Ajustent leurs coefficients selon le gain brut rapporté au risque initial (*R-multiple*), mémorisent leurs marchés/horizons favoris (**`_Specialist`**) et régulent leur seuil dans un couloir borné ($67\,\% - 77,5\,\%$) avec décroissance temporelle anti-blocage. |
| **6. Méta-Essaim (`_Meta`)** | 12 | **Intelligence collective sur signaux frais.** Après 10 jours d'observation, exploitent les signaux récents ($< 35\text{ min}$) des 88 autres bots : suivi du Top 10, inversion des 10 pires bots (`Fade_Bottom10`) et arbitrage de la cohorte d'horizon dominante (`Horizon_Arbiter`). |
| **7. Témoins (`_Temoin`)** | 3 | **Étalons scientifiques.** `Singe_Aleatoire` (bruit et horizon aléatoires), `Le_Permabull` (100 % Long `15M`) et `Le_Permabear` (100 % Short `5M`) servent de groupe de contrôle mathématique. |

---

## Ingénierie du Risque & Calibration V10.0

Pour maîtriser les coûts de friction réels (`0,16 %` A/R tout compris + `0,04 %/jour` de financement), la V10.0 applique une gestion du risque de grade institutionnel :

* **Leviers Réalistes par Classe d'Actifs :** `2x` à `3x` sur les Actions US (`NVDA`, `TSLA`, `AAPL`...), `5x` sur les Indices (`SPY`, `QQQ`), et `4x` à `6x` sur les Matières Premières et Crypto-actifs, avec planchers d'ATR distincts (`0,28 %` en `5m` et `0,48 %` en `15m`).
* **Prise de Profit Asymétrique & Gardien 2 Minutes :** À **$+2,10 \times \text{ATR}$ (TP1)**, le bot sécurise **35 %** de sa position et place son Stop-Loss au *Break-Even* majoré, laissant courir **65 %** de la position vers le **TP2 ($+4,40 \times \text{ATR}$)** sous protection d'un *Trailing Stop* activé à $+2,50 \times \text{ATR}$. Les extrêmes `High/Low` sont surveillés toutes les **2 minutes**.
* **Gestion des Sessions NYSE/NASDAQ & Boucliers Anti-Gap :** Respect natif des horaires de Wall Street (`09:30–16:00 America/New_York`, gestion automatique EST/EDT) et des Futures CME, avec clôture préventive des positions fragiles avant les gaps nocturnes et du week-end.
* **Vrai Demi-Critère de Kelly Empirique :** Dimensionnement strictement proportionnel au capital réel du bot à partir de son **vrai Payoff Ratio net observé** ($b = \text{Gain Moyen Net} / \text{Perte Moyenne Nette}$) :
  $$f^* = 0,55 \times \left( p - \frac{1 - p}{b} \right)$$

---

## Interface de Contrôle & Audit Institutionnel 12 Sections

Le laboratoire est intégralement pilotable depuis Discord :

* `!audit` : Génère le dossier complet **`symbiosis_audit_v10.txt` en 12 sections** (*Profit Factor*, *Payoff Ratio*, *Expectancy*, *Sharpe/Sortino*, décomposition de la friction, **duel `SCALP 5M` vs `SWING 15M` global et sur chacun des 20 marchés**, asymétrie `LONG` vs `SHORT`, excursions `MFE/MAE` en ATR, matrices par régime ADX / session horaire / tranche de score, attribution d'Alpha des 18 indicateurs, santé ML/RL, *bottlenecks* et export CSV enrichi).
* `!hybride` : Tableau de bord en direct comparant les performances `5M` vs `15M` globalement et actif par actif.
* `!sniper` : Menu déroulant interactif sur les **20 marchés** (double lecture `5M` et `15M`, Force Relative S&P 500, Régime ADX, ML et Insiders SEC).
* `!insiders [actions|matieres|crypto]` : Scrutation des achats/ventes `SEC Form 4` directs sur les géants américains et carnets d'ordres *Whales*.
* `!lb`, `!portfolio`, `!chasse`, `!ml`, `!rl`, `!metrics`, `!marches`, `!couts`, `!allpos`, `!resume` : Supervision temps réel de l'essaim.
* `!buy <actif>`, `!sell <actif>`, `!close <actif>`, `!mypos`, `!mystats`, `!rank` : Arène de trading humain sur les 20 actifs (`nvda`, `tsla`, `aapl`, `sp500`, `btc`, `or`...).

---

## Disclaimer & Propriété Intellectuelle

Ce logiciel est un laboratoire de recherche en finance quantitative, data science et modélisation multi-agents à vocation strictement expérimentale et éducative (*Paper Trading*). Les signaux, analyses et statistiques générés ne constituent en aucun cas des conseils financiers ou des incitations à l'investissement sur des fonds réels.

Merci de me contacter préalablement pour toute demande de reproduction, contribution ou utilisation.  
**Usage à des fins commerciales strictement interdit.**

*~ Rémy Mahé*
