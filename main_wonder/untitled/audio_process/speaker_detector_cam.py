import re
import time
import torch, torchaudio
import pathlib
import numpy as np

from modelscope.hub.snapshot_download import snapshot_download
from untitled.audio_process.speakerlab.utils.builder import dynamic_import
from untitled.audio_process.speakerlab.process.processor import FBank

ERes2NetV2_COMMON = {
    'obj': 'speakerlab.models.eres2net.ERes2NetV2.ERes2NetV2',
    'args': {
        'feat_dim': 80,
        'embedding_size': 192,
        'baseWidth': 26,
        'scale': 2,
        'expansion': 2,
    },
}
CAMPPLUS_COMMON = {
    'obj': 'speakerlab.models.campplus.DTDNN.CAMPPlus',
    'args': {
        'feat_dim': 80,
        'embedding_size': 192,
    },
}
supports = {
    'iic/speech_eres2netv2_sv_zh-cn_16k-common': {
        'revision': 'v1.0.1', 
        'model': ERes2NetV2_COMMON,
        'model_pt': 'pretrained_eres2netv2.ckpt',
    },
    # CAM++ trained on 200k labeled speakers
    'iic/speech_campplus_sv_zh-cn_16k-common': {
        'revision': 'v1.0.0', 
        'model': CAMPPLUS_COMMON,
        'model_pt': 'campplus_cn_common.bin',
    }
}

class SpeakerDetector:
    def __init__(self, npz_path, threshold=0.5):
        self.embedding_model = self.load_model()
        self.feature_extractor = FBank(80, sample_rate=16000, mean_nor=True)
        self.spk_names, self.C = self.load_centroid(npz_path)
        self.threshold = threshold

    def load_model(self):
        model_id = "iic/speech_campplus_sv_zh-cn_16k-common"
        local_model_dir = "/home/hdc/new_wonder/untitled/audio_process/speakerlab/pretrained"

        conf = supports[model_id]

        save_dir = pathlib.Path(local_model_dir) / model_id.split('/')[1]
        pretrained_path = save_dir / conf['model_pt']

        if pretrained_path.exists():
            print(f"[INFO] Using cached model at {pretrained_path}")
        else:
            save_dir.mkdir(exist_ok=True, parents=True)
            print(f"[INFO] Downloading model {model_id} ...")

            cache_dir = snapshot_download(model_id, revision=conf['revision'])
            cache_dir = pathlib.Path(cache_dir)

            download_files = ['examples', conf['model_pt']]
            for src in cache_dir.glob('*'):
                if re.search('|'.join(download_files), src.name):
                    dst = save_dir / src.name
                    try:
                        dst.unlink()
                    except FileNotFoundError:
                        pass
                    dst.symlink_to(src)

        pretrained_state = torch.load(pretrained_path, map_location='cpu')

        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        print(f"[INFO] Using Device:{self.device}")
        model_conf = conf['model']
        embedding_model = dynamic_import(model_conf['obj'])(**model_conf['args'])
        embedding_model.load_state_dict(pretrained_state)
        embedding_model.to(self.device)
        embedding_model.eval()

        return embedding_model

    def load_centroid(self, npz_path):
        data = np.load(npz_path)
        spk_names = list(data.keys())
        centroids = [self.l2_normalize(data[k]) for k in spk_names]
        C = np.vstack(centroids)  # (K, D)
        return spk_names, C

    def load_wav(self, wav_file, obj_fs=16000):
        wav, fs = torchaudio.load(wav_file)
        if fs != obj_fs:
            wav, fs = torchaudio.sox_effects.apply_effects_tensor(
                wav, fs, effects=[['rate', str(obj_fs)]]
            )
        if wav.shape[0] > 1:
            wav = wav[0:1, :]
        return wav

    def compute_embedding(self, wav_path):
        wav = self.load_wav(wav_path)
        feat = self.feature_extractor(wav).unsqueeze(0).to(self.device)
        with torch.no_grad():
            emb = self.embedding_model(feat).squeeze(0).cpu().numpy()
        emb = self.l2_normalize(emb)
        return emb

    def l2_normalize(self, v, eps=1e-12):
        v = np.asarray(v, dtype=np.float32).ravel()
        n = np.linalg.norm(v) + eps
        return v / n

    def detect_spk(self, wav_path):
        start_time = time.time()

        emb = self.compute_embedding(wav_path)
        similarity = torch.nn.CosineSimilarity(dim=-1, eps=1e-6)
        scores = similarity(torch.from_numpy(self.C), torch.from_numpy(emb).unsqueeze(0))
        
        # Convert to probability distribution
        probs = torch.nn.functional.softmax(scores * 10.0, dim=0)  # temperature=10

        idx = int(torch.argmax(scores).item())

        end_time = time.time()
        process_time = end_time - start_time
        print(f"[SPK] Process Time: {process_time:.2f}s")

        print("[SPK] Scores:")
        for name, p in zip(self.spk_names, scores):
            print(f"  - {name}: {p.item():.4f}")

        print("[SPK] Probabilities:")
        for name, p in zip(self.spk_names, probs):
            print(f"  - {name}: {p.item():.4f}%")

        # return self.spk_names[idx]

        if float(scores[idx].item()) < 0.4:
            return 'UNK'
        else:
            return self.spk_names[idx]
    
if __name__ == '__main__':
    wav_path = '/home/hdc/new_wonder/opt/recordings/output2.wav'

    npz_path = '/home/hdc/new_wonder/untitled/audio_process/speakerlab/ckpt/CAM++_swskhi_concat.npz'
    detector = SpeakerDetector(npz_path)
    speaker, distance = detector.detect_spk(wav_path)

    print(f"User: {speaker}")