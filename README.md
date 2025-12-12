```markdown
# Bedrock Batch Inference - Claude Images Workaround

This repository demonstrates the correct format for using images with Anthropic Claude models in Amazon Bedrock Batch Inference.

## Issue

When using S3 URI references for images in Claude batch inference, all records fail with:
```
{"errorCode":400,"errorMessage":"messages.0.content.0.image.source: Field required"}
```

## Root Cause

Anthropic Claude models do NOT appear to support S3 URI references in batch inference. Images must be base64-encoded in the request payload.

## Solution

Use base64 encoding to create your .jsonl

1. ❌ **FAILING approach**: S3 URI format (reproduces the error)
2. ✅ **WORKING approach**: Base64-encoded images (correct format)

```

## References

- [Bedrock Batch Inference Documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/batch-inference-data.html)
- [Bedrock Claude Messages API](https://docs.aws.amazon.com/bedrock/latest/userguide/model-parameters-anthropic-claude-messages.html)
