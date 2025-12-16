import time
import torch
import torchaudio
from transformers import WhisperProcessor, WhisperModel

from .whisper_model import WonderClassifier, WhisperEncoderClassifier

CKPT_PATH = "/home/ailab/jetson_server/whisper_att1.pt"
MODEL_NAME = 'openai/whisper-tiny'

class WakeWordDetector:
    def __init__(self, sampling_rate=16000, threshold=0.8, device=None):
        print(f"Whisper WakeWord: threshold - {threshold}")
        if device is None:
            self.device = torch.device('cuda' if torch.cuda.is_available() else "cpu")
        self.device = device
        self.sampling_rate = sampling_rate
        self.threshold = threshold

        self.processor = WhisperProcessor.from_pretrained(MODEL_NAME)
        self.model = WhisperEncoderClassifier(num_encoder_layers=1).to(device)
        checkpoint = torch.load(CKPT_PATH, map_location=device)
        self.model.load_state_dict(checkpoint["model"])
        self.model.eval()

    def pad_tensor(self, tensor, target_length):
        pad_len = target_length - tensor.size(-1)
        if pad_len <= 0:
            return tensor
        return torch.nn.functional.pad(tensor, (0, pad_len))  # pad right

    def detect_batch(self, wav_file_paths):
        tensors = []
        max_len = 0

        for path in wav_file_paths:
            waveform, sr = torchaudio.load(path)
            waveform = waveform.squeeze().numpy()
            inputs = self.processor(waveform, sampling_rate=sr, return_tensors="pt", padding="do_not_pad")
            tensor = inputs["input_features"].squeeze(0)  # [80, T]
            tensors.append(tensor)
            max_len = max(max_len, tensor.size(-1))

        # padding
        padded = [self.pad_tensor(t, max_len) for t in tensors]  # List[80, T]
        batch_tensor = torch.stack(padded).to(self.device)  # [B, 80, T]
        
        with torch.no_grad():
            logits = self.model(batch_tensor)
            probs = torch.sigmoid(logits).squeeze(dim=-1).cpu().numpy().tolist()

        results = []
        for score in probs:
            detected = score >= self.threshold
            results.append((float(score), detected))

        return results

    def detect(self, wav_file_path):
        if isinstance(self.model, WonderClassifier):
            x = self.whisper_encoding(wav_file_path)
        elif isinstance(self.model, WhisperEncoderClassifier):
            x = self.base_encoding(wav_file_path)

        with torch.no_grad():
            logit = self.model(x)
            prob = torch.sigmoid(logit).item()
            pred_label = int(prob > self.threshold)

        return prob, pred_label

    def base_encoding(self, wav_file_path):
        waveform, sr = torchaudio.load(wav_file_path)
        waveform = waveform.squeeze().numpy()

        inputs = self.processor(waveform, sampling_rate=sr, return_tensors="pt", padding="do_not_pad")
        input_tensor = inputs["input_features"].squeeze(0)
        input_tensor = input_tensor.unsqueeze(0)

        return input_tensor.to(self.device)

    def whisper_encoding(self, wav_file_path):
        whisper_model = WhisperModel.from_pretrained(MODEL_NAME, )
        whisper_model.eval()

        waveform, sr = torchaudio.load(wav_file_path)
        inputs = self.processor(waveform.squeeze(), sampling_rate=self.sampling_rate, return_tensors='pt', padding="do_not_pad")

        with torch.no_grad():
            encoder_out = whisper_model.encoder(**inputs).last_hidden_state
            pooled = encoder_out.mean(dim=1).squeeze(0)

        return pooled.unsqueeze(0).to(self.device)
    
if __name__ == '__main__':
    wav_path = '/home/ailab/jetson_server/wonder119.wav'
    wav_path_list = ['/home/ailab/jetson_server/wonder119.wav', '/home/ailab/jetson_server/wonder119.wav']
    detector = WakeWordDetector(device='cpu')
    score, detected = detector.detect(wav_path)

    results = detector.detect_batch(wav_path_list)
    print("Results")
    print(results)

    print(f"Wake Word Score: {score:.4f}")
    if detected:
        print("Wake word detected!")
    else:
        print("Wake word not detected!")
