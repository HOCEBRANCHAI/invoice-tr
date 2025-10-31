# s3_utils.py
import boto3
import json
from botocore.exceptions import ClientError

BUCKET_NAME = 'vat-analysis'
USER_FOLDER = 'users/'
s3 = boto3.client('s3')

def user_exists(username):
    try:
        s3.head_object(Bucket=BUCKET_NAME, Key=f"{USER_FOLDER}{username}.json")
        return True
    except ClientError:
        return False

def save_user(username, hashed_pw):
    user_data = {"username": username, "password": hashed_pw}
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=f"{USER_FOLDER}{username}.json",
        Body=json.dumps(user_data)
    )

def get_user(username):
    try:
        obj = s3.get_object(Bucket=BUCKET_NAME, Key=f"{USER_FOLDER}{username}.json")
        return json.loads(obj['Body'].read().decode('utf-8'))
    except ClientError:
        return None

