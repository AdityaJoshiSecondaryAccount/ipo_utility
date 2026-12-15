
from django.db.backends.sqlite3 import base

try:
    from pysqlcipher3 import dbapi2 as Database
except ImportError as e1:
    try:
        import sqlcipher3 as Database
    except ImportError as e2:
        try:
            from sqlcipher3 import dbapi2 as Database
        except ImportError as e3:
            raise ImportError(f"SQLCipher3 is not installed or failed to load. (pysqlcipher3: {e1}, sqlcipher3: {e2}, sqlcipher3.dbapi2: {e3})")

class SQLCipherCursorWrapper(Database.Cursor):
    def execute(self, query, params=None):
        if params is None:
            return super().execute(query)
        query = self.convert_query(query)
        return super().execute(query, params)

    def executemany(self, query, params=None):
        query = self.convert_query(query)
        return super().executemany(query, params)

    def convert_query(self, query):
        return query.replace('%s', '?')

# Register adapters for pysqlcipher3 to handle Django types
import datetime
import decimal
import hashlib
import math
import operator
import random
import statistics

Database.register_adapter(decimal.Decimal, str)
Database.register_adapter(datetime.date, lambda d: d.isoformat())
Database.register_adapter(datetime.time, lambda t: t.isoformat())
Database.register_adapter(datetime.datetime, lambda dt: dt.isoformat(" "))

from django.db.backends.sqlite3 import features

# Django registers these SQL functions in its own get_new_connection(), which this backend replaces
# (the SQLCipher key has to be set first). Without them, queries such as `date_time__date__lte` fail
# with "no such function". Same list as django/db/backends/sqlite3/base.py in Django 3.2, except
# `PRAGMA foreign_keys = ON`: that would change what existing desktop databases accept.
def register_django_functions(conn):
    none_guard = base.none_guard
    functions = [
        ('django_date_extract', 2, base._sqlite_datetime_extract),
        ('django_date_trunc', 4, base._sqlite_date_trunc),
        ('django_datetime_cast_date', 3, base._sqlite_datetime_cast_date),
        ('django_datetime_cast_time', 3, base._sqlite_datetime_cast_time),
        ('django_datetime_extract', 4, base._sqlite_datetime_extract),
        ('django_datetime_trunc', 4, base._sqlite_datetime_trunc),
        ('django_time_extract', 2, base._sqlite_time_extract),
        ('django_time_trunc', 4, base._sqlite_time_trunc),
        ('django_time_diff', 2, base._sqlite_time_diff),
        ('django_timestamp_diff', 2, base._sqlite_timestamp_diff),
        ('django_format_dtdelta', 3, base._sqlite_format_dtdelta),
        ('regexp', 2, base._sqlite_regexp),
        ('ACOS', 1, none_guard(math.acos)),
        ('ASIN', 1, none_guard(math.asin)),
        ('ATAN', 1, none_guard(math.atan)),
        ('ATAN2', 2, none_guard(math.atan2)),
        ('BITXOR', 2, none_guard(operator.xor)),
        ('CEILING', 1, none_guard(math.ceil)),
        ('COS', 1, none_guard(math.cos)),
        ('COT', 1, none_guard(lambda x: 1 / math.tan(x))),
        ('DEGREES', 1, none_guard(math.degrees)),
        ('EXP', 1, none_guard(math.exp)),
        ('FLOOR', 1, none_guard(math.floor)),
        ('LN', 1, none_guard(math.log)),
        ('LOG', 2, none_guard(lambda x, y: math.log(y, x))),
        ('LPAD', 3, base._sqlite_lpad),
        ('MD5', 1, none_guard(lambda x: hashlib.md5(x.encode()).hexdigest())),
        ('MOD', 2, none_guard(math.fmod)),
        ('PI', 0, lambda: math.pi),
        ('POWER', 2, none_guard(operator.pow)),
        ('RADIANS', 1, none_guard(math.radians)),
        ('REPEAT', 2, none_guard(operator.mul)),
        ('REVERSE', 1, none_guard(lambda x: x[::-1])),
        ('RPAD', 3, base._sqlite_rpad),
        ('SHA1', 1, none_guard(lambda x: hashlib.sha1(x.encode()).hexdigest())),
        ('SHA224', 1, none_guard(lambda x: hashlib.sha224(x.encode()).hexdigest())),
        ('SHA256', 1, none_guard(lambda x: hashlib.sha256(x.encode()).hexdigest())),
        ('SHA384', 1, none_guard(lambda x: hashlib.sha384(x.encode()).hexdigest())),
        ('SHA512', 1, none_guard(lambda x: hashlib.sha512(x.encode()).hexdigest())),
        ('SIGN', 1, none_guard(lambda x: (x > 0) - (x < 0))),
        ('SIN', 1, none_guard(math.sin)),
        ('SQRT', 1, none_guard(math.sqrt)),
        ('TAN', 1, none_guard(math.tan)),
        ('RAND', 0, random.random),
    ]
    for name, arg_count, function in functions:
        conn.create_function(name, arg_count, function)
    conn.create_aggregate('STDDEV_POP', 1, base.list_aggregate(statistics.pstdev))
    conn.create_aggregate('STDDEV_SAMP', 1, base.list_aggregate(statistics.stdev))
    conn.create_aggregate('VAR_POP', 1, base.list_aggregate(statistics.pvariance))
    conn.create_aggregate('VAR_SAMP', 1, base.list_aggregate(statistics.variance))

class DatabaseFeatures(features.DatabaseFeatures):
    @property
    def max_query_params(self):
        return 999

class DatabaseWrapper(base.DatabaseWrapper):
    features_class = DatabaseFeatures

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.features.can_return_columns_from_insert = False

    def get_new_connection(self, conn_params):
        conn = Database.connect(**conn_params)
        
        password = self.settings_dict.get('PASSWORD')
        if password:
            # For SQLCipher, the key must be set before any other operation.
            # Using standard PRAGMA syntax.
            conn.execute(f"PRAGMA key = '{password}'")
            
        register_django_functions(conn)
        return conn

    def create_cursor(self, name=None):
        return self.connection.cursor(factory=SQLCipherCursorWrapper)


