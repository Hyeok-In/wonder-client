import time
import numpy as np
from pyannote.audio import Model, Inference

PYANNOTE_KEY = 'NEW _ HF _ TOKEN'

class SpeakerDetector:
    def __init__(self, npz_path):
        self.model = Model.from_pretrained("pyannote/embedding", use_auth_token=PYANNOTE_KEY)
        self.inference = Inference(self.model, window='whole')
        self.spk_names, self.C = self.load_centroid(npz_path)

    def load_centroid(self, npz_path):
        data = np.load(npz_path)
        spk_names = list(data.keys())
        centroids = [self.l2_normalize(data[k]) for k in spk_names]
        C = np.vstack(centroids)  # (K, D)
        return spk_names, C

    def l2_normalize(self, v, eps=1e-12):
        v = np.asarray(v, dtype=np.float32).ravel()
        n = np.linalg.norm(v) + eps
        return v / n

    def detect_spk(self, wav_path):
        start_time = time.time()
        spk_emb = self.get_spk_emb(wav_path)

        sims = self.C @ spk_emb
        order = np.argsort(-sims)

        idx = int(order[0])
        end_time = time.time()
        process_time = end_time - start_time
        print(f"Process Time: {process_time:.2f}s")
        return self.spk_names[idx] #, float(sims[idx])
    
    def get_spk_emb(self, wav_path):
        emb = self.inference(wav_path)
        emb = np.asarray(emb, dtype=np.float32).ravel()
        emb = self.l2_normalize(emb)
        return emb
    
if __name__ == '__main__':
    wav_path = '/home/ailab/jetson_server/pin_wonder/pin_sk/other_1y3fosof.wav'

    npz_path = 'centroids.npz'
    detector = SpeakerDetector(npz_path)
    speaker = detector.detect_spk(wav_path)

    print(f"User: {speaker}")