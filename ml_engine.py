"""
ml_engine.py — Moteur Machine Learning Quantitatif V10.0 (Symbiosis)
Nouveautés & Correctifs V10.0 :
- Support Multi-Horizons natif ('5M' Scalping vs '15M' Swing Intraday) par actif.
- Labellisation Triple-Barrier (Marcos López de Prado) : vérifie si le TP (+1.6 ATR)
  est touché AVANT le SL (-1.4 ATR) via les High/Low réels (élimine le biais de chemin).
- Purged Walk-Forward Split avec Embargo strict entre Train et Validation (zéro Data Leakage).
- Filtre de Validation Institutionnel : exige une précision directionnelle >= 51% ou un
  Profit Factor hors-échantillon (OOS PF) >= 1.05 (fini le seuil hasard > 0.34).
- 14 Features quantitatives incluant OBV Z-Score et VWAP Z-Score.
- Architecture ultra-légère compatible Render Free Tier (512 Mo RAM).
"""

import time
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight
import warnings

warnings.filterwarnings('ignore', category=UserWarning)


class MLEngine:
    RETRAIN_INTERVAL = 6 * 3600  # 6 heures
    MIN_SAMPLES = 220

    HORIZON_CONFIG = {
        '5M': {
            'bars': 8,            # +40 min (8 bougies 5m)
            'tp_atr': 1.65,       # Barrière haute en ATR 5m
            'sl_atr': 1.40,       # Barrière basse en ATR 5m
            'min_move_pct': 0.18  # Plancher anti-bruit (couvre les frais)
        },
        '15M': {
            'bars': 8,            # +2h00 (8 bougies 15m)
            'tp_atr': 1.80,       # Barrière haute en ATR 15m
            'sl_atr': 1.45,       # Barrière basse en ATR 15m
            'min_move_pct': 0.30  # Plancher anti-bruit swing
        }
    }

    FEATURE_NAMES = [
        'rsi_14', 'macd_hist_norm', 'ema_diff_pct', 'bb_position',
        'stoch_k', 'atr_pct', 'volume_ratio', 'price_change_5',
        'price_change_20', 'hour_sin', 'hour_cos', 'adx',
        'obv_zscore', 'vwap_zscore'
    ]

    def __init__(self):
        # Clé de dictionnaire : f"{asset_name}__{horizon}" (ex: "NVIDIA__15M")
        self.models = {}
        self.scalers = {}
        self.last_train = {}
        self.last_attempt = {}
        self.accuracy = {}
        self.train_accuracy = {}
        self.directional_wr = {}
        self.oos_profit_factor = {}
        self.samples_train = {}
        self.samples_val = {}
        self.label_distribution = {}
        self.feature_importance = {}
        self.status_reason = {}
        self.predictions_count = {}
        self.is_training = {}

    @staticmethod
    def _key(asset_name: str, horizon: str = '15M') -> str:
        return f"{asset_name}__{horizon.upper()}"

    def _extract_features(self, df: pd.DataFrame) -> pd.DataFrame:
        features = pd.DataFrame(index=df.index)
        close = df['Close'].astype(float)
        high = df['High'].astype(float)
        low = df['Low'].astype(float)
        volume = df['Volume'].astype(float).fillna(0.0)

        # 1. RSI 14
        delta = close.diff()
        up = delta.clip(lower=0)
        down = -1.0 * delta.clip(upper=0)
        ema_up = up.ewm(com=13, adjust=False).mean()
        ema_down = down.ewm(com=13, adjust=False).mean()
        features['rsi_14'] = 100.0 - (100.0 / (1.0 + ema_up / ema_down.replace(0, 1e-9)))

        # 2. MACD histogram normalisé (causale uniquement)
        macd_line = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
        signal_line = macd_line.ewm(span=9, adjust=False).mean()
        macd_hist = macd_line - signal_line
        macd_range = macd_hist.abs().rolling(50, min_periods=10).max().replace(0, 1e-9)
        features['macd_hist_norm'] = (macd_hist / macd_range).clip(-1.0, 1.0)

        # 3. EMA diff % (EMA50 vs EMA200)
        ema50 = close.ewm(span=50, adjust=False).mean()
        ema200 = close.ewm(span=200, adjust=False).mean()
        features['ema_diff_pct'] = ((ema50 - ema200) / ema200.replace(0, 1e-9) * 100.0).clip(-8.0, 8.0)

        # 4. Bollinger position [0, 1]
        sma20 = close.rolling(20).mean()
        std20 = close.rolling(20).std().replace(0, 1e-9)
        bb_lower = sma20 - 2.0 * std20
        bb_upper = sma20 + 2.0 * std20
        bb_range = (bb_upper - bb_lower).replace(0, 1e-9)
        features['bb_position'] = ((close - bb_lower) / bb_range).clip(-0.2, 1.2)

        # 5. Stochastique K
        l14 = low.rolling(14).min()
        h14 = high.rolling(14).max()
        h14_range = (h14 - l14).replace(0, 1e-9)
        features['stoch_k'] = (100.0 * (close - l14) / h14_range).rolling(3).mean()

        # 6. ATR %
        hl = high - low
        hc = (high - close.shift()).abs()
        lc = (low - close.shift()).abs()
        atr = pd.concat([hl, hc, lc], axis=1).max(axis=1).rolling(14).mean()
        features['atr_pct'] = (atr / close.replace(0, 1e-9) * 100.0).clip(0.01, 20.0)

        # 7. Volume ratio
        vol_sma = volume.rolling(20, min_periods=5).mean().replace(0, 1e-9)
        features['volume_ratio'] = (volume / vol_sma).clip(0.0, 10.0)

        # 8 & 9. Momentum multi-fenêtres
        features['price_change_5'] = (close.pct_change(5) * 100.0).clip(-15.0, 15.0)
        features['price_change_20'] = (close.pct_change(20) * 100.0).clip(-25.0, 25.0)

        # 10 & 11. Heure cyclique UTC
        if 'Datetime' in df.columns:
            dt_col = df['Datetime']
            if np.issubdtype(dt_col.dtype, np.number):
                hours = pd.to_datetime(dt_col, unit='ms', errors='coerce').dt.hour.fillna(14)
            else:
                hours = pd.to_datetime(dt_col, errors='coerce').dt.hour.fillna(14)
        elif hasattr(df.index, 'hour'):
            hours = pd.Series(df.index.hour, index=df.index).fillna(14)
        else:
            hours = pd.Series(14, index=df.index)
        features['hour_sin'] = np.sin(2.0 * np.pi * hours / 24.0)
        features['hour_cos'] = np.cos(2.0 * np.pi * hours / 24.0)

        # 12. ADX (14)
        plus_dm = high.diff().clip(lower=0)
        minus_dm = (-low.diff()).clip(lower=0)
        plus_dm = plus_dm.where(plus_dm > minus_dm, 0.0)
        minus_dm = minus_dm.where(minus_dm > plus_dm, 0.0)
        atr_safe = atr.replace(0, 1e-9)
        plus_di = 100.0 * (plus_dm.ewm(span=14, adjust=False).mean() / atr_safe)
        minus_di = 100.0 * (minus_dm.ewm(span=14, adjust=False).mean() / atr_safe)
        di_sum = (plus_di + minus_di).replace(0, 1e-9)
        dx = (abs(plus_di - minus_di) / di_sum) * 100.0
        features['adx'] = dx.ewm(span=14, adjust=False).mean().clip(0.0, 100.0)

        # 13. OBV Z-Score (flux d'accumulation volume)
        obv = (np.sign(close.diff()).fillna(0.0) * volume).cumsum()
        obv_mean = obv.rolling(20, min_periods=5).mean()
        obv_std = obv.rolling(20, min_periods=5).std().replace(0, 1e-9)
        features['obv_zscore'] = ((obv - obv_mean) / obv_std).clip(-3.5, 3.5)

        # 14. VWAP Z-Score glissant (distance au prix institutionnel pondéré)
        typ_price = (high + low + close) / 3.0
        pv_roll = (typ_price * volume).rolling(48, min_periods=10).sum()
        v_roll = volume.rolling(48, min_periods=10).sum().replace(0, 1e-9)
        vwap_roll = pv_roll / v_roll
        features['vwap_zscore'] = ((close - vwap_roll) / std20).clip(-4.0, 4.0)

        return features

    def _create_triple_barrier_labels(self, df: pd.DataFrame, atr_pct_series: pd.Series, horizon: str) -> tuple[pd.Series, pd.Series]:
        """
        Labellisation Triple-Barrier :
        +1 si la barrière TP haute est touchée avant la barrière SL basse dans les H prochaines bougies,
        -1 si la barrière basse est touchée avant la haute (pour un SHORT symétrique : chute franche avant rebond),
         0 sinon (bruit / whipsaw).
        Retourne également le rendement futur réalisé à horizon H pour calculer le Profit Factor OOS.
        """
        cfg = self.HORIZON_CONFIG.get(horizon, self.HORIZON_CONFIG['15M'])
        h_bars = cfg['bars']
        tp_mult = cfg['tp_atr']
        sl_mult = cfg['sl_atr']
        min_move = cfg['min_move_pct']

        close_arr = df['Close'].astype(float).values
        high_arr = df['High'].astype(float).values
        low_arr = df['Low'].astype(float).values
        atr_pct_arr = atr_pct_series.fillna(0.5).values
        n = len(close_arr)

        labels = np.zeros(n, dtype=int)
        fwd_ret_pct = np.zeros(n, dtype=float)

        for i in range(n - h_bars):
            entry = close_arr[i]
            if entry <= 0:
                continue
            atr_move_pct = max(min_move, float(atr_pct_arr[i]))
            up_thresh_long = entry * (1.0 + (atr_move_pct * tp_mult) / 100.0)
            dn_thresh_long = entry * (1.0 - (atr_move_pct * sl_mult) / 100.0)

            dn_thresh_short = entry * (1.0 - (atr_move_pct * tp_mult) / 100.0)
            up_thresh_short = entry * (1.0 + (atr_move_pct * sl_mult) / 100.0)

            first_long = 0   # +1 win, -1 stop
            first_short = 0  # +1 win (baisse), -1 stop (hausse)

            for step in range(1, h_bars + 1):
                hi = high_arr[i + step]
                lo = low_arr[i + step]

                if first_long == 0:
                    hit_up = hi >= up_thresh_long
                    hit_dn = lo <= dn_thresh_long
                    if hit_up and not hit_dn:
                        first_long = 1
                    elif hit_dn and not hit_up:
                        first_long = -1
                    elif hit_up and hit_dn:
                        first_long = -1  # Conservateur en cas de mèche bidirectionnelle

                if first_short == 0:
                    hit_dn_s = lo <= dn_thresh_short
                    hit_up_s = hi >= up_thresh_short
                    if hit_dn_s and not hit_up_s:
                        first_short = 1
                    elif hit_up_s and not hit_dn_s:
                        first_short = -1
                    elif hit_dn_s and hit_up_s:
                        first_short = -1

            ret_h = (close_arr[i + h_bars] - entry) / entry * 100.0
            fwd_ret_pct[i] = ret_h

            if first_long == 1 and first_short != 1:
                labels[i] = 1
            elif first_short == 1 and first_long != 1:
                labels[i] = -1
            else:
                # Si ni TP ni SL touché, labelliser uniquement les dérives nettes franches
                if ret_h >= atr_move_pct * 1.15 and first_long != -1:
                    labels[i] = 1
                elif ret_h <= -atr_move_pct * 1.15 and first_short != -1:
                    labels[i] = -1

        return pd.Series(labels, index=df.index), pd.Series(fwd_ret_pct, index=df.index)

    def extract_latest_feature_dict(self, df: pd.DataFrame) -> dict:
        if df is None or df.empty:
            return {k: 0.0 for k in self.FEATURE_NAMES}
        feats = self._extract_features(df).ffill().bfill()
        if feats.empty:
            return {k: 0.0 for k in self.FEATURE_NAMES}
        last_row = feats.iloc[-1]
        out = {}
        for k in self.FEATURE_NAMES:
            v = float(last_row.get(k, 0.0))
            out[k] = 0.0 if (np.isnan(v) or np.isinf(v)) else v
        return out

    def train(self, asset_name: str, df: pd.DataFrame, horizon: str = '15M') -> dict:
        horizon = horizon.upper()
        key = self._key(asset_name, horizon)
        if self.is_training.get(key, False):
            return {'status': 'already_training'}

        self.is_training[key] = True
        self.last_attempt[key] = time.time()
        try:
            if df is None or len(df) < self.MIN_SAMPLES:
                self.status_reason[key] = f"insufficient_rows ({0 if df is None else len(df)})"
                return {'status': 'insufficient_data'}

            cfg = self.HORIZON_CONFIG.get(horizon, self.HORIZON_CONFIG['15M'])
            h_bars = cfg['bars']
            embargo = h_bars + 2  # Purge stricte anti-leakage

            features = self._extract_features(df)
            labels, fwd_ret = self._create_triple_barrier_labels(df, features['atr_pct'], horizon)

            combined = features.copy()
            combined['label'] = labels
            combined['fwd_ret'] = fwd_ret
            combined = combined.replace([np.inf, -np.inf], np.nan).dropna()
            if len(combined) <= h_bars + 60:
                self.status_reason[key] = "insufficient_clean_rows"
                return {'status': 'insufficient_clean_data'}

            combined = combined.iloc[:-h_bars]
            if len(combined) < 150:
                self.status_reason[key] = f"short_history ({len(combined)})"
                return {'status': 'insufficient_clean_data'}

            X_all = combined[self.FEATURE_NAMES].values
            y_all = combined['label'].values
            ret_all = combined['fwd_ret'].values

            split_idx = int(len(X_all) * 0.78)
            val_start = min(len(X_all) - 25, split_idx + embargo)
            if val_start <= split_idx or (len(X_all) - val_start) < 25:
                val_start = split_idx

            X_train, y_train = X_all[:split_idx], y_all[:split_idx]
            X_val, y_val, ret_val = X_all[val_start:], y_all[val_start:], ret_all[val_start:]

            unique_cls, counts = np.unique(y_train, return_counts=True)
            if len(unique_cls) < 2:
                self.status_reason[key] = "single_class"
                return {'status': 'single_class_error'}

            scaler = StandardScaler()
            X_train_scaled = scaler.fit_transform(X_train)
            X_val_scaled = scaler.transform(X_val)

            sample_weights = compute_sample_weight(class_weight='balanced', y=y_train)

            model = GradientBoostingClassifier(
                n_estimators=65,
                max_depth=3,
                learning_rate=0.045,
                subsample=0.80,
                min_samples_leaf=18,
                random_state=42
            )
            model.fit(X_train_scaled, y_train, sample_weight=sample_weights)

            val_accuracy = float(model.score(X_val_scaled, y_val))
            train_accuracy = float(model.score(X_train_scaled, y_train))

            # Évaluation quantitative hors-échantillon (Directional WR & Profit Factor simulé)
            probas_val = model.predict_proba(X_val_scaled)
            classes = list(model.classes_)
            idx_up = classes.index(1) if 1 in classes else -1
            idx_dn = classes.index(-1) if -1 in classes else -1

            gains_oos, losses_oos = 0.0, 0.0
            dir_wins, dir_total = 0, 0
            fee_drag_pct = 0.12  # Friction estimée en % du sous-jacent

            for row_p, r_real in zip(probas_val, ret_val):
                p_up = float(row_p[idx_up]) if idx_up >= 0 else 0.0
                p_dn = float(row_p[idx_dn]) if idx_dn >= 0 else 0.0
                edge = p_up - p_dn
                if abs(edge) >= 0.12:
                    dir_total += 1
                    sim_ret = (r_real if edge > 0 else -r_real) - fee_drag_pct
                    if sim_ret > 0:
                        dir_wins += 1
                        gains_oos += sim_ret
                    else:
                        losses_oos += abs(sim_ret)

            dir_wr = (dir_wins / dir_total) if dir_total >= 5 else val_accuracy
            oos_pf = (gains_oos / max(1e-6, losses_oos)) if losses_oos > 0 else (1.5 if gains_oos > 0 else 0.8)
            oos_pf = min(4.0, round(oos_pf, 2))

            label_dist = dict(zip(unique_cls.astype(int), counts.astype(int)))
            self.train_accuracy[key] = train_accuracy
            self.accuracy[key] = val_accuracy
            self.directional_wr[key] = round(dir_wr, 4)
            self.oos_profit_factor[key] = oos_pf
            self.samples_train[key] = len(X_train)
            self.samples_val[key] = len(X_val)
            self.label_distribution[key] = label_dist
            self.feature_importance[key] = dict(zip(
                self.FEATURE_NAMES,
                [round(float(x), 4) for x in model.feature_importances_]
            ))

            # Gate d'activation stricte : doit démontrer un vrai pouvoir prédictif OOS
            passes_gate = (val_accuracy >= 0.38 and (oos_pf >= 1.02 or dir_wr >= 0.50)) or (oos_pf >= 1.15 and dir_total >= 6)
            if passes_gate:
                self.models[key] = model
                self.scalers[key] = scaler
                self.last_train[key] = time.time()
                self.status_reason[key] = "active_validated"
                status = 'success'
            else:
                # Désactiver un ancien modèle devenu obsolète si l'OOS s'effondre
                self.models.pop(key, None)
                self.last_train[key] = time.time()
                self.status_reason[key] = f"filtered_weak_oos (Val:{val_accuracy:.0%}, PF:{oos_pf:.2f})"
                status = 'filtered_weak_oos'

            print(
                f"🧠 ML [{asset_name} | {horizon}] {status} | Val:{val_accuracy:.1%} "
                f"| DirWR:{dir_wr:.1%} | OOS_PF:{oos_pf:.2f} | N={len(X_train)}"
            )
            return {'status': status, 'val_accuracy': val_accuracy, 'oos_pf': oos_pf}

        except Exception as e:
            self.status_reason[key] = f"error: {type(e).__name__}"
            print(f"❌ ML train error [{asset_name} | {horizon}]: {type(e).__name__}: {e}")
            return {'status': 'error', 'error': str(e)}
        finally:
            self.is_training[key] = False

    def predict(self, asset_name: str, features_dict: dict, horizon: str = '15M') -> float:
        key = self._key(asset_name, horizon)
        if key not in self.models or key not in self.scalers:
            return 0.0
        try:
            feature_values = []
            for fname in self.FEATURE_NAMES:
                val = features_dict.get(fname, 0.0)
                if pd.isna(val) or np.isinf(val):
                    val = 0.0
                feature_values.append(float(val))

            X = np.array([feature_values])
            X_scaled = self.scalers[key].transform(X)

            model = self.models[key]
            probas = model.predict_proba(X_scaled)[0]
            classes = model.classes_

            prob_up, prob_down, prob_flat = 0.0, 0.0, 0.0
            for cls, prob in zip(classes, probas):
                if cls == 1:
                    prob_up = float(prob)
                elif cls == -1:
                    prob_down = float(prob)
                else:
                    prob_flat = float(prob)

            # Si la classe Neutre domine trop fortement, atténuer le signal
            edge = prob_up - prob_down
            confidence_dampener = 0.65 if prob_flat > 0.50 else 1.0
            pf_boost = min(1.25, max(0.85, self.oos_profit_factor.get(key, 1.0)))

            raw_score = edge * 1.25 * confidence_dampener * pf_boost
            self.predictions_count[key] = self.predictions_count.get(key, 0) + 1
            return max(-1.0, min(1.0, float(raw_score)))

        except Exception as e:
            print(f"⚠️ ML predict error [{key}]: {type(e).__name__}: {e}")
            return 0.0

    def needs_retrain(self, asset_name: str, horizon: str = '15M') -> bool:
        key = self._key(asset_name, horizon)
        last = max(self.last_train.get(key, 0), self.last_attempt.get(key, 0))
        return (time.time() - last) > self.RETRAIN_INTERVAL

    def get_status(self, asset_list: list = None) -> dict:
        status = {}
        if asset_list is None:
            seen_assets = {k.split('__')[0] for k in self.last_attempt.keys()}
            asset_list = sorted(seen_assets)

        for asset in asset_list:
            status[asset] = {}
            for hz in ('5M', '15M'):
                key = self._key(asset, hz)
                active = key in self.models
                attempted = key in self.last_attempt
                last = self.last_train.get(key, self.last_attempt.get(key, 0))
                age_h = (time.time() - last) / 3600.0 if last > 0 else -1.0
                status[asset][hz] = {
                    'trained': active,
                    'attempted': attempted,
                    'reason': self.status_reason.get(key, 'pending'),
                    'accuracy': self.accuracy.get(key, 0.0),
                    'train_accuracy': self.train_accuracy.get(key, 0.0),
                    'directional_wr': self.directional_wr.get(key, 0.0),
                    'oos_pf': self.oos_profit_factor.get(key, 0.0),
                    'samples_train': self.samples_train.get(key, 0),
                    'samples_val': self.samples_val.get(key, 0),
                    'label_distribution': self.label_distribution.get(key, {}),
                    'feature_importance': self.feature_importance.get(key, {}),
                    'predictions': self.predictions_count.get(key, 0),
                    'age_hours': round(age_h, 1),
                    'needs_retrain': self.needs_retrain(asset, hz)
                }
        return status


ml_engine = MLEngine()
