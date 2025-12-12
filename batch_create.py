import boto3
import json
import base64
import time
import sagemaker

# Configuration
BUCKET_NAME = 'bedrock-batch-test-<account-id>'  # UPDATE THIS TO YOUR OWN ACCOUNT!
ROLE_ARN = sagemaker.get_execution_role() # I am using SageMaker NBI to run this code, please alter as required!
ACCOUNT_ID = boto3.client('sts').get_caller_identity()['Account']
REGION = 'eu-central-1'
NUM_RECORDS = 100  # Minimum required

# Initialize clients
s3_client = boto3.client('s3', region_name=REGION)
bedrock = boto3.client('bedrock', region_name=REGION)

print("=" * 80)
print("CONFIGURATION")
print("=" * 80)
print(f"Bucket: {BUCKET_NAME}")
print(f"Role ARN: {ROLE_ARN}")
print(f"Account: {ACCOUNT_ID}")
print(f"Region: {REGION}")
print(f"Records to create: {NUM_RECORDS}")

# Verify image exists (here I am doing a very basic test that just asks it to describe the same image 100 times)
try:
    s3_client.head_object(Bucket=BUCKET_NAME, Key='test-images/test-image.png')
    print("✓ Test image verified in S3")
except Exception as e:
    print(f"\n❌ ERROR: Test image not found!")
    print(f"   Run setup script first")
    raise SystemExit("Setup required")

# ============================================================================
# STEP 1: Create FAILING input - 100 records with S3 URI format
# ============================================================================

print("\n" + "=" * 80)
print(f"CREATING FAILING INPUT ({NUM_RECORDS} records with S3 URI format)")
print("=" * 80)

with open('/tmp/input_failing.jsonl', 'w') as f:
    for i in range(NUM_RECORDS):
        record = {
            "recordId": f"failing_record_{i+1:03d}",
            "modelInput": {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 1024,
                "messages": [{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "image": {
                                "format": "png",
                                "source": {
                                    "s3Location": {
                                        "uri": f"s3://{BUCKET_NAME}/test-images/test-image.png",
                                        "bucketOwner": ACCOUNT_ID
                                    }
                                }
                            }
                        },
                        {
                            "type": "text",
                            "text": f"What is in this image? This is test {i+1}."
                        }
                    ]
                }]
            }
        }
        f.write(json.dumps(record) + '\n')

print(f"✓ Created {NUM_RECORDS} records with S3 URI format")
print("  Structure: S3 URI reference (will FAIL)")

# ============================================================================
# STEP 2: Create WORKING input - 100 records with base64 format
# ============================================================================

print("\n" + "=" * 80)
print(f"CREATING WORKING INPUT ({NUM_RECORDS} records with base64 format)")
print("=" * 80)

# Download and encode image ONCE
print("Downloading and encoding image...")
response = s3_client.get_object(
    Bucket=BUCKET_NAME,
    Key='test-images/test-image.png'
)
image_bytes = response['Body'].read()
base64_image = base64.b64encode(image_bytes).decode('utf-8')

print(f"✓ Image encoded: {len(image_bytes)} bytes → {len(base64_image)} base64 chars")

# Create 100 records with the same encoded image
print(f"Creating {NUM_RECORDS} records...")
with open('/tmp/input_working.jsonl', 'w') as f:
    for i in range(NUM_RECORDS):
        record = {
            "recordId": f"working_record_{i+1:03d}",
            "modelInput": {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 1024,
                "messages": [{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": base64_image
                            }
                        },
                        {
                            "type": "text",
                            "text": f"What is in this image? This is test {i+1}."
                        }
                    ]
                }]
            }
        }
        f.write(json.dumps(record) + '\n')

print(f"✓ Created {NUM_RECORDS} records with base64 format")
print("  Structure: base64 encoded (will WORK)")

# Check file sizes
import os
failing_size = os.path.getsize('/tmp/input_failing.jsonl')
working_size = os.path.getsize('/tmp/input_working.jsonl')

print(f"\nFile sizes:")
print(f"  Failing (S3 URI):  {failing_size:,} bytes ({failing_size/1024:.1f} KB)")
print(f"  Working (base64):  {working_size:,} bytes ({working_size/1024/1024:.1f} MB)")

# ============================================================================
# STEP 3: Submit batch jobs
# ============================================================================

print("\n" + "=" * 80)
print("SUBMITTING BATCH JOBS")
print("=" * 80)

def submit_job(local_file, s3_key_prefix, job_name_prefix):
    """Upload file and create batch job"""
    
    # Upload to S3
    s3_key = f'batch-inputs/{s3_key_prefix}.jsonl'
    print(f"\nUploading {local_file}...")
    s3_client.upload_file(local_file, BUCKET_NAME, s3_key)
    input_uri = f"s3://{BUCKET_NAME}/{s3_key}"
    print(f"✓ Uploaded to: {input_uri}")
    
    # Create job
    job_name = f"{job_name_prefix}-{int(time.time())}"
    
    try:
        print(f"Creating batch job: {job_name}")
        response = bedrock.create_model_invocation_job(
            roleArn=ROLE_ARN,
            modelId="anthropic.claude-3-5-sonnet-20240620-v1:0",
            jobName=job_name,
            inputDataConfig={
                "s3InputDataConfig": {
                    "s3Uri": input_uri
                }
            },
            outputDataConfig={
                "s3OutputDataConfig": {
                    "s3Uri": f"s3://{BUCKET_NAME}/batch-outputs/{s3_key_prefix}/"
                }
            }
        )
        
        job_arn = response['jobArn']
        job_id = job_arn.split('/')[-1]
        print(f"✅ Job created successfully!")
        print(f"   ARN: {job_arn}")
        print(f"   ID: {job_id}")
        return job_arn, job_id
        
    except Exception as e:
        print(f"❌ Job creation failed!")
        print(f"   Error: {str(e)}")
        return None, None

# Submit both jobs
print("\n" + "-" * 80)
print("Job 1: FAILING (S3 URI format - Customer's approach)")
print("-" * 80)
failing_job_arn, failing_job_id = submit_job(
    '/tmp/input_failing.jsonl',
    'failing-s3-uri',
    'test-failing'
)

print("\n" + "-" * 80)
print("Job 2: WORKING (base64 format - Correct approach)")
print("-" * 80)
working_job_arn, working_job_id = submit_job(
    '/tmp/input_working.jsonl',
    'working-base64',
    'test-working'
)

# ============================================================================
# STEP 4: Monitor jobs
# ============================================================================

print("\n" + "=" * 80)
print("MONITORING JOBS")
print("=" * 80)
print("Note: Batch jobs can take several minutes to complete")
print("Checking every 60 seconds...")

def check_job(job_id, label):
    """Check job status"""
    if not job_id:
        return 'Skipped', None
    
    try:
        response = bedrock.get_model_invocation_job(jobIdentifier=job_id)
        status = response['status']
        
        if status == 'Completed':
            output_uri = response['outputDataConfig']['s3OutputDataConfig']['s3Uri']
            return 'Completed', output_uri
        elif status == 'Failed':
            msg = response.get('message', 'No message')
            return 'Failed', msg
        else:
            return status, None
    except Exception as e:
        return 'Error', str(e)

# Monitor until complete
max_wait = 1800  # 30 minutes (batch jobs can take a while)
start_time = time.time()
results = {}

while time.time() - start_time < max_wait:
    elapsed = int(time.time() - start_time)
    print(f"\n--- Check at T+{elapsed}s ({elapsed//60}m {elapsed%60}s) ---")
    
    if 'failing' not in results and failing_job_id:
        status, data = check_job(failing_job_id, "FAILING")
        print(f"  FAILING job: {status}")
        if status in ['Completed', 'Failed', 'Error']:
            results['failing'] = (status, data)
            print(f"    ✓ Finished: {status}")
    
    if 'working' not in results and working_job_id:
        status, data = check_job(working_job_id, "WORKING")
        print(f"  WORKING job: {status}")
        if status in ['Completed', 'Failed', 'Error']:
            results['working'] = (status, data)
            print(f"    ✓ Finished: {status}")
    
    if len(results) == 2:
        print("\n✅ Both jobs finished!")
        break
    
    if len(results) < 2:
        time.sleep(60)  # Check every minute

# ============================================================================
# STEP 5: Analyze results
# ============================================================================

print("\n" + "=" * 80)
print("RESULTS ANALYSIS")
print("=" * 80)

def analyze_output(output_uri, label):
    """Download and analyze job output"""
    if not output_uri:
        print(f"\n{label}: No output available")
        return
    
    print(f"\n{label}:")
    print(f"Output URI: {output_uri}")
    
    # Parse S3 URI
    parts = output_uri.replace('s3://', '').split('/', 1)
    bucket = parts[0]
    prefix = parts[1] if len(parts) > 1 else ''
    
    # List output files
    response = s3_client.list_objects_v2(Bucket=bucket, Prefix=prefix)
    
    if 'Contents' not in response:
        print("  No output files found")
        return
    
    # Find .jsonl.out file
    for obj in response['Contents']:
        key = obj['Key']
        if key.endswith('.jsonl.out'):
            print(f"  Output file: s3://{bucket}/{key}")
            
            # Download and analyze
            obj_response = s3_client.get_object(Bucket=bucket, Key=key)
            content = obj_response['Body'].read().decode('utf-8')
            
            lines = content.strip().split('\n')
            total = len(lines)
            errors = 0
            successes = 0
            
            print(f"\n  Total records: {total}")
            
            # Analyze first few and count errors
            for i, line in enumerate(lines[:5]):  # Show first 5
                result = json.loads(line)
                record_id = result.get('recordId', 'N/A')
                
                if 'error' in result or 'errorCode' in result:
                    errors += 1
                    if i < 3:  # Show first 3 errors
                        print(f"\n  Record {i+1}: {record_id}")
                        print(f"    ❌ ERROR")
                        print(f"       Code: {result.get('errorCode', 'N/A')}")
                        print(f"       Message: {result.get('errorMessage', 'N/A')}")
                elif 'modelOutput' in result:
                    successes += 1
                    if i < 3:  # Show first 3 successes
                        print(f"\n  Record {i+1}: {record_id}")
                        print(f"    ✅ SUCCESS")
                        output = result['modelOutput']
                        if 'content' in output:
                            for block in output['content']:
                                if block.get('type') == 'text':
                                    text = block['text']
                                    preview = text[:100] + "..." if len(text) > 100 else text
                                    print(f"       Response: {preview}")
            
            # Count remaining
            for line in lines[5:]:
                result = json.loads(line)
                if 'error' in result or 'errorCode' in result:
                    errors += 1
                elif 'modelOutput' in result:
                    successes += 1
            
            print(f"\n  Summary:")
            print(f"    ✅ Successes: {successes}/{total}")
            print(f"    ❌ Errors: {errors}/{total}")

# Analyze results
if 'failing' in results:
    status, data = results['failing']
    if status == 'Completed':
        analyze_output(data, "FAILING JOB (S3 URI format)")
    else:
        print(f"\nFAILING JOB: {status}")
        if data:
            print(f"  Details: {data}")

if 'working' in results:
    status, data = results['working']
    if status == 'Completed':
        analyze_output(data, "WORKING JOB (base64 format)")
    else:
        print(f"\nWORKING JOB: {status}")
        if data:
            print(f"  Details: {data}")

print("\n" + "=" * 80)
print("TEST COMPLETE")
print("=" * 80)
print("\nExpected outcome:")
print("  FAILING job → All 100 records show Error 400")
print("  WORKING job → All 100 records succeed with image descriptions")
