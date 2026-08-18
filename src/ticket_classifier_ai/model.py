import torch
import torch.nn as nn
from transformers import AutoModelForSequenceClassification

class TicketClassifier(nn.Module):
    def __init__(self, model_name="distilbert-base-uncased", num_labels=5):
        super().__init__()
        self.model = AutoModelForSequenceClassification.from_pretrained(model_name, num_labels=num_labels)
        
    def forward(self, input_ids, attention_mask=None):
        outputs = self.model(input_ids=input_ids, attention_mask=attention_mask)
        return outputs.logits
