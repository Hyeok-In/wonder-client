import torch
import torch.nn as nn
from transformers import WhisperProcessor, WhisperModel
    
class WonderClassifier(nn.Module):
    def __init__(self, input_dim=384, hidden_dim=64):
        super().__init__()
        self.model = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 1),
            # nn.Sigmoid()  # or remove this if using BCEWithLogitsLoss
        )
    
    def forward(self, x):
        return self.model(x)

class WhisperEncoderClassifier(nn.Module):
    def __init__(self, input_dim=384, hidden_dim=64, num_encoder_layers=2, freeze=True):
        super().__init__()

        # Load Whisper model
        whisper_model = WhisperModel.from_pretrained("openai/whisper-tiny")

        if freeze:
            for param in whisper_model.encoder.parameters():
                param.requires_grad = False

        # 1. Front-end: conv projection + positional embedding
        self.conv1 = whisper_model.encoder.conv1
        self.conv2 = whisper_model.encoder.conv2
        self.embed_positions = whisper_model.encoder.embed_positions  # nn.Embedding
        self.layer_norm = whisper_model.encoder.layer_norm
        self.dropout_layer = nn.Dropout(p=whisper_model.config.dropout)

        # 2. Encoder attention layers (slice only N layers)
        self.encoder_layers = whisper_model.encoder.layers[:num_encoder_layers]

        # 3. Classification head
        self.classifier = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, 1)  # BCEWithLogitsLoss 사용 시 sigmoid 생략
        )

    def forward(self, input_features):
        """
        input_features: [B, 80, T] — from WhisperProcessor
        """
        # Conv1d expects [B, C, T]
        x = input_features  # [B, T, 80] → [B, 80, T]
        x = self.conv1(x)                   # [B, 384, T]
        x = self.conv2(x)                   # [B, 384, T]
        x = x.transpose(1, 2)               # [B, T, 384]

        # Positional Embedding
        position_ids = torch.arange(x.size(1), dtype=torch.long, device=x.device).unsqueeze(0)  # [1, T]
        pos_emb = self.embed_positions(position_ids)  # [1, T, 384]
        x = x + pos_emb

        x = self.layer_norm(x)
        x = self.dropout_layer(x)

        # Encoder layers (only first N)
        for layer in self.encoder_layers:
            x = layer(x, attention_mask=None, layer_head_mask=None)[0]  # [B, T, 384]

        # Temporal pooling (mean over time)
        x = x.mean(dim=1)  # [B, 384]

        # Classification
        out = self.classifier(x)  # [B, 1]
        return out

def count_parameters(model):
    total = sum(p.numel() for p in model.parameters())
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return total, trainable

if __name__ == '__main__':
    model = WhisperEncoderClassifier(freeze=True)
    total_params, trainable_params = count_parameters(model)
    print(f"Total parameters: {total_params:,}")
    print(f"Trainable parameters: {trainable_params:,}")
    print(model)