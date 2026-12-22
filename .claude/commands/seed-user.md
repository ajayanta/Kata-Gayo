---
description: create a single dummy user in the database
allowed-tools: Read, Bash(Python:*)
---
Read database/db.py to understand the users table, schema and get_dp() helper.
Then write and run a python script using Bash that:
1.Generate a realistic random Nepalese user using your own knowledge of common Nepali names across regions:
-Name: a realistic Nepali + last name
-Email:derived from the name with a random 2-3 digit number suffix (eg. rahul.sharma91@gmail.com)
-password:"password123" hashed with werkzeug's generate_password_hash
-create_at: current datetime

2.check if the generated email already exists in the user table. It it does, regenerate until unique
3.Inserts the user into the database using the same get_db() pattern found in db.py
4.Prints confirmation:
-id
-name
-email