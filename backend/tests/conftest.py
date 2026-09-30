import os
import tempfile
os.environ['DATA_DIR']=tempfile.mkdtemp(prefix='catbutler-test-')
os.environ['JWT_SECRET']='test-only-secret-not-for-production-0123456789'

