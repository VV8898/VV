import os
import csv
import pymysql
from datetime import datetime

def get_csv_files(folder_path):
    """
    获取指定文件夹下所有的CSV文件路径
    
    参数:
        folder_path: 文件夹路径
        
    返回:
        CSV文件的完整路径列表
    """
    csv_files = []
    for file in os.listdir(folder_path):
        if file.endswith('.csv'):
            csv_files.append(os.path.join(folder_path, file))
    return csv_files

def analyze_csv(file_path):
    """
    分析CSV文件，读取表头和前两行样本数据
    
    参数:
        file_path: CSV文件路径
        
    返回:
        (headers, sample_data): 表头列表和样本数据列表
        如果读取失败，返回 (None, None)
    """
    try:
        with open(file_path, 'r', encoding='gbk') as f:
            reader = csv.reader(f)
            headers = next(reader)
            sample_data = []
            for i, row in enumerate(reader):
                if i < 2:
                    sample_data.append(row)
                else:
                    break
        return headers, sample_data
    except Exception as e:
        print(f"读取文件 {file_path} 失败: {e}")
        return None, None

def connect_mysql(host, port, user, password, database=None):
    """
    连接MySQL数据库
    
    参数:
        host: MySQL主机地址
        port: MySQL端口
        user: 用户名
        password: 密码
        database: 数据库名(可选)
        
    返回:
        数据库连接对象，连接失败返回None
    """
    try:
        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            charset='utf8mb4',
            use_unicode=True
        )
        return conn
    except Exception as e:
        print(f"连接MySQL失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
        return None

def list_databases(host, port, user, password):
    """
    列出MySQL服务器上所有可用的数据库
    
    参数:
        host: MySQL主机地址
        port: MySQL端口
        user: 用户名
        password: 密码
        
    返回:
        数据库名称列表
    """
    conn = None
    try:
        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            charset='utf8mb4',
            use_unicode=True
        )
        cursor = conn.cursor()
        cursor.execute("SHOW DATABASES")
        databases = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return databases
    except Exception as e:
        print(f"列出数据库失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
        return []
    finally:
        if conn:
            conn.close()

def get_db_tables(conn):
    """
    获取数据库中所有表的名称
    
    参数:
        conn: 数据库连接对象
        
    返回:
        表名称列表
    """
    tables = []
    try:
        cursor = conn.cursor()
        cursor.execute("SHOW TABLES")
        for row in cursor.fetchall():
            tables.append(row[0])
        cursor.close()
    except Exception as e:
        print(f"获取表列表失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
    return tables

def get_table_columns(conn, table_name):
    """
    获取指定表的所有列名
    
    参数:
        conn: 数据库连接对象
        table_name: 表名
        
    返回:
        列名列表
    """
    columns = []
    try:
        cursor = conn.cursor()
        cursor.execute(f"DESCRIBE `{table_name}`")
        for row in cursor.fetchall():
            columns.append(row[0])
        cursor.close()
    except Exception as e:
        print(f"获取表 {table_name} 列信息失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
    return columns

def get_latest_date(conn, table_name, date_column):
    """
    获取表中日期列的最大值(最新日期)
    
    参数:
        conn: 数据库连接对象
        table_name: 表名
        date_column: 日期列名
        
    返回:
        最新日期值，如果没有数据或出错返回None
    """
    try:
        cursor = conn.cursor()
        sql = f"SELECT MAX(`{date_column}`) FROM `{table_name}`"
        cursor.execute(sql)
        result = cursor.fetchone()
        cursor.close()
        if result and result[0]:
            return result[0]
        return None
    except Exception as e:
        print(f"获取表 {table_name} 最新日期失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
        return None

def insert_data(conn, table_name, headers, rows, db_columns):
    """
    将数据批量插入到数据库表中
    
    参数:
        conn: 数据库连接对象
        table_name: 目标表名
        headers: CSV表头列表
        rows: 要插入的数据行列表
        db_columns: 数据库表的列名列表
        
    返回:
        成功插入的记录数
    """
    try:
        cursor = conn.cursor()
        
        matched_pairs = []
        for i, header in enumerate(headers):
            if header in db_columns:
                matched_pairs.append((i, header))
        
        if not matched_pairs:
            print("没有匹配的列")
            return 0
        
        indices = [pair[0] for pair in matched_pairs]
        quoted_headers = [f"`{pair[1].replace('%', '%%')}`" for pair in matched_pairs]
        placeholders = ', '.join(['%s'] * len(quoted_headers))
        columns = ', '.join(quoted_headers)
        
        sql = f"INSERT INTO `{table_name}` ({columns}) VALUES ({placeholders})"
        
        filtered_rows = []
        for row in rows:
            filtered_row = []
            for idx in indices:
                if idx < len(row):
                    val = row[idx]
                    if val == '':
                        filtered_row.append(None)
                    else:
                        filtered_row.append(val)
                else:
                    filtered_row.append(None)
            filtered_rows.append(filtered_row)
        
        cursor.executemany(sql, filtered_rows)
        conn.commit()
        cursor.close()
        return cursor.rowcount
    except Exception as e:
        print(f"插入数据到 {table_name} 失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
        conn.rollback()
        return 0

def main():
    """
    主函数：执行CSV数据导入到MySQL数据库的完整流程
    
    流程:
        1. 连接MySQL服务器并列出可用数据库
        2. 连接指定的数据库
        3. 获取数据库中的所有表
        4. 遍历当前文件夹下的CSV文件
        5. 根据文件名匹配数据库表(不区分大小写)
        6. 读取CSV数据，只导入比数据库最新日期更新的数据
        7. 将数据插入到对应的数据库表中
    """
    host = 'localhost'
    port = 3306
    user = 'root'
    password = '123456'
    database = '语音'
    folder_path = '.'
    
    print("尝试连接MySQL服务器...")
    databases = list_databases(host, port, user, password)
    print(f"可用数据库列表: {databases}")
    
    if database not in databases:
        print(f"错误: 数据库 '{database}' 不存在")
        return
    
    conn = connect_mysql(host, port, user, password, database)
    if not conn:
        print("无法连接到数据库")
        return
    
    print(f"成功连接到数据库: {database}")
    
    db_tables = get_db_tables(conn)
    print(f"数据库中的表: {db_tables}")
    
    csv_files = get_csv_files(folder_path)
    print(f"找到的CSV文件: {len(csv_files)} 个")
    
    for csv_file in csv_files:
        file_name = os.path.basename(csv_file)
        table_name_from_file = file_name.split('_')[0]
        print(f"\n处理文件: {file_name}")
        print(f"推测表名: {table_name_from_file}")
        
        target_table = None
        for table in db_tables:
            if table.lower() == table_name_from_file.lower():
                target_table = table
                break
        
        if not target_table:
            print(f"未找到匹配的表: {table_name_from_file}")
            continue
        
        headers, sample_data = analyze_csv(csv_file)
        if not headers:
            print(f"无法读取CSV文件: {csv_file}")
            continue
        
        db_columns = get_table_columns(conn, target_table)
        print(f"数据库表 {target_table} 的列数: {len(db_columns)}")
        print(f"CSV表头列数: {len(headers)}")
        
        matched_count = sum(1 for h in headers if h in db_columns)
        print(f"匹配的列数: {matched_count}")
        
        if matched_count == 0:
            print("警告: 没有匹配的列")
            continue
        
        date_column = None
        for col in db_columns:
            if '日期' in col or '时间' in col:
                date_column = col
                break
        
        if date_column:
            print(f"找到日期列: {date_column}")
            latest_date = get_latest_date(conn, target_table, date_column)
            print(f"表 {target_table} 的最新日期: {latest_date}")
        else:
            print("未找到日期列")
            latest_date = None
        
        try:
            with open(csv_file, 'r', encoding='gbk') as f:
                reader = csv.reader(f)
                next(reader)
                
                rows_to_insert = []
                date_index = headers.index(date_column) if date_column and date_column in headers else -1
                
                for row in reader:
                    if len(row) == 0:
                        continue
                    
                    skip_row = False
                    if latest_date and date_column and date_index >= 0 and date_index < len(row):
                        date_str = row[date_index]
                        if date_str:
                            try:
                                row_date = datetime.strptime(date_str, '%Y/%m/%d')
                                latest_date_str = str(latest_date)
                                latest_date_obj = datetime.strptime(latest_date_str, '%Y-%m-%d')
                                if row_date <= latest_date_obj:
                                    skip_row = True
                            except Exception:
                                pass
                    
                    if not skip_row:
                        rows_to_insert.append(row)
                
                if rows_to_insert:
                    inserted_count = insert_data(conn, target_table, headers, rows_to_insert, db_columns)
                    print(f"成功插入 {inserted_count} 条记录到 {target_table}")
                else:
                    print(f"没有需要插入的新数据")
        except Exception as e:
            print(f"处理CSV文件 {csv_file} 失败: {str(e).encode('utf-8', errors='replace').decode('utf-8')}")
    
    conn.close()
    print("\n数据导入完成")

if __name__ == '__main__':
    main()
