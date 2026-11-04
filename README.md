# Symbiosis Algorithm Trading (V9.0)
### Laboratoire Quantitatif Multi-Agents, Machine Learning & Intelligence en Essaim

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)
![Scikit-Learn](https://img.shields.io/badge/ML-GradientBoosting-orange?logo=scikit-learn&logoColor=white)
![CCXT](https://img.shields.io/badge/Market_Data-CCXT_%26_yFinance-success)
![Finnhub](https://img.shields.io/badge/SEC_Filings-Finnhub_API-1abc9c)
![Discord](https://img.shields.io/badge/Interface-Discord.py-5865F2?logo=discord&logoColor=white)
![Status](https://img.shields.io/badge/Version-9.0_(100_Agents)-purple)

**Symbiosis Algorithm Trading** est un laboratoire de recherche quantitative automatisé qui fait s'affronter en temps réel **100 robots de trading autonomes** sur 6 marchés mondiaux (**Bitcoin, Solana, Or, Argent, Platine et Pétrole WTI**).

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

## Fonctionnement Global de l'Écosystème

Toutes les **10 minutes**, le moteur central interroge simultanément quatre dimensions d'information pour chacun des 6 actifs étudiés :

* **La Micro et Macro-Structure des Prix (`CCXT` & `yFinance`) :** Croisement des tendances de fond sur 1 heure (EMA 50/200) avec la dynamique court terme sur 5 minutes (ATR, ADX, Bandes de Bollinger, Keltner, Ichimoku, Supertrend, VWAP institutionnel et flux de volumes OBV).
* **Le Sentiment Lexical de l'Actualité (`NLP VADER` & `RSS/Finnhub`) :** Analyse sémantique en temps réel des dépêches financières mondiales pour quantifier la peur ou l'euphorie médiatique.
* **La Scrutation des Initiés & Baleines (`InsiderEngine`) :** Inspection automatisée des formulaires officiels **SEC Form 4** aux États-Unis (achats/ventes réels sur le marché libre par les dirigeants des géants miniers, pétroliers et crypto) couplée à l'analyse de la profondeur du carnet d'ordres (*Orderbook Imbalance*).
* **L'Inférence Prédictive (`Scikit-Learn`) :** Six modèles `GradientBoostingClassifier` (un par actif), ré-entraînés automatiquement toutes les 6 heures avec des seuils de labellisation dynamiques indexés sur la volatilité ($\pm 0,85 \times \text{ATR}$).

---

## Les 7 Familles d'Agents (100 Bots)

Chaque agent dispose d'un capital initial virtuel de $300\,\$$ et appartient à l'une des 7 grandes familles évolutives :

| Famille | Quota | Rôle dans le Laboratoire & Logique Quantitative |
| :--- | :---: | :--- |
| **1. Confirmation (`_Confirm`)** | 22 | **Chasseurs de flux directionnels.** Inclut le champion historique **`Kelly_Optimizer_V7_Confirm`**, le suivi multi-timeframe, ainsi que des spécialistes du *Pullback* (achat sur repli), du *Squeeze* (explosion post-compression), des *Killzones* horaires (Londres/NY) et des flux d'initiés SEC (**`_Insider`**). |
| **2. Retournement (`_Retourn`)** | 18 | **Exploitation des excès statistiques (*Mean Reversion*).** Jouent le retour vers le VWAP journalier, les divergences Prix/Volume OBV et les chasses à la liquidité (**`_StopHunt`**) après balayage des mèches extrêmes. |
| **3. Caméléons (`_Cameleon`)** | 15 | **Agents polymorphes.** Mesurent en continu la force de la tendance via l'indice **ADX (14)** pour basculer automatiquement entre un cerveau *Confirmation* ($\text{ADX} \ge 25$) et un cerveau *Retournement* ($\text{ADX} < 25$). |
| **4. Machine Learning (`_ML`)** | 15 | **Agents prédictifs.** Pilotés par les probabilités des arbres `GradientBoosting` à horizon 30–60 minutes, hybrides avec le volume, la macro-tendance ou les déclarations d'initiés. |
| **5. Auto-Adaptatifs (`_RL`)** | 15 | **Apprentissage par renforcement en ligne (*Policy Gradient*).** Réécrivent leurs propres coefficients après chaque trade clôturé, mémorisent leurs actifs de prédilection (**`_Specialist`**) et ajustent dynamiquement leur seuil d'exigence (**`_AutoThresh`**). |
| **6. Méta-Essaim (`_Meta`)** | 12 | **Intelligence collective.** Après une période d'observation stricte de 14 jours, ces bots n'analysent plus les graphiques mais **les positions des 88 autres bots** : ils copient le consensus du Top 10 (`Crowd_Top10`) ou prennent l'exact opposé des 5 pires bots (`Fade_Bottom5`). |
| **7. Témoins (`_Temoin`)** | 3 | **Étalons scientifiques.** `Singe_Aleatoire` (bruit pur), `Le_Permabull` (100 % Long) et `Le_Permabear` (100 % Short) permettent de vérifier mathématiquement si la performance des autres familles relève du talent algorithmique ou du hasard. |

---

## Ingénierie du Risque & Calibration V9.0

Pour survivre aux coûts de friction réels (Frais Maker `0,02 %`, Spread/Slippage `0,08 %`, Funding `0,06 %/jour`), le moteur applique une discipline institutionnelle stricte :

* **Sélectivité Haute Conviction (Seuil 71 % & Position Unique) :** Aucun agent standard n'est autorisé à ouvrir une position sans atteindre un score de confluence de **71 %**, avec une limite stricte d'**une seule position active à la fois** par bot et un temps de repos obligatoire après chaque clôture (45 min après un gain, 90 min après une perte).
* **Plancher d'ATR Anti-Frais & Prise de Profit Partielle (TP1 + Break-Even) :** L'ouverture est bloquée si la volatilité est trop faible pour couvrir au moins 3,6 fois les frais aller-retour. À **$+1,8 \times \text{ATR}$ (TP1)**, le bot sécurise 50 % de ses gains en banque et déplace son Stop-Loss au *Break-Even* majoré des frais, laissant courir le solde vers le **TP2 ($+3,8 \times \text{ATR}$)**.
* **Détecteur de Choc (`shock_anticipation`) :** Pénalise les marchés indécis (ADX < 20) et les contradictions d'indicateurs, mais possède un coupe-circuit prioritaire capable de détecter les anomalies de volumes (*Baleines*, *Squeeze*, *Stop-Hunt*) pour anticiper les décrochages violents.
* **Bouclier Anti-Gap du Week-end :** Sur les matières premières (Or, Argent, Platine, Pétrole), gel des entrées le vendredi dès 19h00 UTC et clôture préventive à 21h00 UTC des positions fragiles avant la fermeture hebdomadaire des marchés.
* **Dimensionnement par Demi-Critère de Kelly :** Modulation dynamique de la marge engagée entre 12 % et 35 % selon l'espérance mathématique prouvée de chaque agent :
  $$f^* = \frac{1}{2} \left( p - \frac{1 - p}{b} \right)$$

---

## Interface de Contrôle & Télémétrie Discord

Le laboratoire est intégralement pilotable depuis Discord, qui sert à la fois de salle des marchés, d'outil d'audit et d'arène de compétition (un opérateur humain pouvant affronter les 100 bots avec les mêmes règles de frais) :

* `!sniper` : Tableau de bord interactif par actif (Prix, ATR %, Régime ADX, Détecteur de Choc, Score Initiés SEC, Prédiction ML et Consensus des familles).
* `!insiders` : Rapport détaillé de l'agent web scrutant les achats/ventes des dirigeants (`SEC Form 4 : Code P vs Code S`) et les murs d'ordres *Whales*.
* `!audit` : Génère et exporte un fichier complet de diagnostic (`symbiosis_audit_v9.txt`) détaillant les PnL Bruts vs Frais vs Nets, la rentabilité par marché, la durée moyenne des trades et les statistiques CSV des 100 bots.
* `!lb` & `!portfolio` : Classement général paginé des 100 bots et focus sur l'élite du Top 10.
* `!chasse` : Suivi de l'incubation de 14 jours et des cibles traquées par les Méta-Bots (`Crowd_Top10` & `Fade_Bottom5`).
* `!ml` & `!rl` : Inspection des métriques de validation des modèles `GradientBoosting` et de la mutation des poids des bots Auto-Adaptatifs.
* `!marches`, `!couts`, `!allpos`, `!resume` : Outils de supervision macro-économique et comptable du fonds.
* `!buy <actif>`, `!sell <actif>`, `!close <actif>`, `!mypos`, `!mystats`, `!rank` : Commandes dédiées au trader humain.

---

## Disclaimer & Propriété Intellectuelle

Ce logiciel est un laboratoire de recherche en finance quantitative, data science et modélisation multi-agents à vocation strictement expérimentale et éducative (*Paper Trading*). Les signaux, analyses et statistiques générés ne constituent en aucun cas des conseils financiers ou des incitations à l'investissement sur des fonds réels.

Merci de me contacter préalablement pour toute demande de reproduction, contribution ou utilisation.  
**Usage à des fins commerciales strictement interdit.**

*~ Rémy Mahé*
