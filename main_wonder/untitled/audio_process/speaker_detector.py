import re
import time
import torch, torchaudio
import pathlib
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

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

class SpeakerDetector():
    def __init__(self, model_name):
        self.model_name = model_name
        self.local_model_dir = "/home/hdc/new_wonder/untitled/audio_process/speakerlab/pretrained"
        self.model_candidate = {
            "ECAPA-TDNN": "iic/speech_ecapa-tdnn_sv_en_voxceleb_16k",
            "ERes2Net": "iic/speech_eres2net_sv_zh-cn_16k-common",
            "ERes2NetV2": "iic/speech_eres2netv2_sv_zh-cn_16k-common",
            "CAM++": "iic/speech_campplus_sv_zh-cn_16k-common"
        }

        self.emb_model, self.feature_extractor = self.load_emb_model(model_name)

    def load_emb_model(self, model_name):
        model_id = self.model_candidate[model_name]

        # 모델 다운로드 및 로딩
        assert model_id in supports, f"[ERROR] Unsupported model_id: {model_id}"
        conf = supports[model_id]

        save_dir = pathlib.Path(self.local_model_dir) / model_id.split('/')[1]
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

        feature_extractor = FBank(80, sample_rate=16000, mean_nor=True)

        return embedding_model, feature_extractor
    
    def load_npz_as_dict(self, npz_path, exclude_keys=None):
        """
        Load a .npz file and return it as a standard Python dictionary.
        Works for both single embeddings and lists of embeddings.
        """
        if exclude_keys is None:
            exclude_keys = []
        
        data = np.load(npz_path, allow_pickle=True)
        npz_dict = {}

        for key in data.files:
            if key in exclude_keys:
                continue
            value = data[key]
            # if stored object is array of objects (e.g. list of numpy arrays)
            if value.ndim == 1:
                value = value.reshape(1, -1)

            # object type (e.g., list of embeddings) → convert to numpy array
            elif value.dtype == object:
                emb_list = []
                for e in value:
                    e = np.array(e)
                    if e.ndim == 1:
                        e = e.reshape(1, -1)
                    emb_list.append(e)
                value = np.vstack(emb_list)

            npz_dict[key] = value
        
        # print(f"Enroll Utterance for each Speaker: {npz_dict[key].shape[0]}")
        return npz_dict
    
    def detect_spk(self, wav_path, npz_dict, unk_threshold=None):
        query_emb = self.compute_embedding(wav_path)
        query_emb = query_emb.reshape(1, -1)
        
        best_speaker = None
        best_score = -1.0
        max_sims = []
        # 각 화자별 cosine similarity 계산
        for spk, embs in npz_dict.items():
            sims = cosine_similarity(query_emb, embs)  # (1, N)
            max_sim = np.max(sims)                  # 해당 화자의 최고 유사도
            max_sims.append(max_sim)
            print(f"[{spk}] Max Score: {max_sim:.4f}")
            
            if max_sim > best_score:
                best_score = max_sim
                best_speaker = spk

        ## Detect in Closed-set
        if isinstance(unk_threshold, dict):
            thr = unk_threshold.get(best_speaker, None)
            if thr is not None and best_score < thr:
                print(f"[INFO] {best_speaker} max_sim={best_score:.4f} < threshold={thr:.4f} → Unknown speaker")
                return 'UNK'
        ## use Fixed threshold
        elif isinstance(unk_threshold, (int, float)):  
            if best_score < threshold:
                print(f"[INFO] prediction={best_speaker}, max_sim={best_score:.4f} < global threshold={threshold:.4f} → Unknown speaker")
                return 'UNK'
        return best_speaker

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
            emb = self.emb_model(feat).squeeze(0).cpu().numpy()
        return emb

def compute_confidence_softmax(scores, temperature=10.0):
    vals = np.array(scores)
    probs = np.exp(vals * temperature)
    probs = probs / np.sum(probs)
    max_conf = float(np.max(probs))
    return max_conf
    
if __name__ == '__main__':
    model_name = "ERes2NetV2"
    exclude_keys=['jy', 'hi', 'sk']
    spk_detector = SpeakerDetector(model_name)
    
    all_npz_path = '/home/hdc/new_wonder/untitled/audio_process/speakerlab/ckpt/ERes2NetV2_all.npz'
    all_dict = spk_detector.load_npz_as_dict(all_npz_path, exclude_keys=exclude_keys)
    print(all_dict)
    
    fixed_threshold = 0.53
    spk_threshold = { ## min intra
        'bk': 0.45,
        'jg': 0.44,
        'sw': 0.48,
        'sk': 0.34,
        'jy': 0.36,
        'hi': 0.42
    }
    
    query_wav = '/home/hdc/new_wonder/untitled/audio_process/speakerlab/ckpt/ERes2NetV2_all.npz'
    spk, _ = spk_detector.detect_spk(query_wav, all_dict, spk_threshold)
    print(spk)