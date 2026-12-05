#!/usr/bin/env python3
"""
Demo Data Validation and Testing Script

验证 demo 数据的完整性和正确性
"""

import json
import sys
from pathlib import Path

def validate_pdb_file(pdb_path: str) -> bool:
    """验证 PDB 文件格式"""
    try:
        with open(pdb_path) as f:
            lines = f.readlines()
        
        # 检查 ATOM 记录
        atom_lines = [l for l in lines if l.startswith('ATOM')]
        if not atom_lines:
            print(f"❌ No ATOM records found in {pdb_path}")
            return False
        
        # 检查 END 记录
        end_found = any(l.startswith('END') for l in lines)
        if not end_found:
            print(f"⚠️  No END record in {pdb_path}")
        
        print(f"✅ PDB file valid: {len(atom_lines)} atoms")
        return True
    except Exception as e:
        print(f"❌ Error reading {pdb_path}: {e}")
        return False


def validate_json_file(json_path: str) -> bool:
    """验证 JSON 配置文件格式"""
    try:
        with open(json_path) as f:
            data = json.load(f)
        
        # 检查是否是结果清单（有 job_id）或任务配置（有 receptor）
        if 'job_id' in data:
            # 结果清单
            if 'top_9_poses' in data:
                print(f"✅ JSON file valid: Results manifest with {len(data['top_9_poses'])} poses")
            else:
                print(f"✅ JSON file valid: Results manifest")
            return True
        
        # 检查必需字段（任务配置）
        required = ['receptor', 'peptide', 'parameters']
        for key in required:
            if key not in data:
                print(f"❌ Missing required field: {key}")
                return False
        
        # 检查嵌套字段
        if 'filename' not in data['receptor'] or 'filename' not in data['peptide']:
            print(f"❌ Missing filename in receptor/peptide")
            return False
        
        print(f"✅ JSON file valid: {data.get('job_name', 'Unnamed job')}")
        return True
    except json.JSONDecodeError as e:
        print(f"❌ JSON parse error in {json_path}: {e}")
        return False
    except Exception as e:
        print(f"❌ Error reading {json_path}: {e}")
        return False


def validate_demo_data() -> bool:
    """完整验证所有 demo 数据"""
    # demo 目录在项目根目录下
    demo_dir = Path(__file__).parent.parent / "demo"
    all_valid = True
    
    print("=" * 60)
    print("🧪 DEMO DATA VALIDATION")
    print("=" * 60)
    
    # 验证 PDB 文件
    print("\n📋 PDB Files:")
    for pdb_file in ['sample-receptor.pdb', 'sample-peptide.pdb']:
        pdb_path = demo_dir / pdb_file
        if pdb_path.exists():
            if not validate_pdb_file(str(pdb_path)):
                all_valid = False
        else:
            print(f"❌ File not found: {pdb_path}")
            all_valid = False
    
    # 验证 JSON 配置文件
    print("\n📋 JSON Configuration Files:")
    for json_file in ['demo-job-task.json', 'demo-job-task-quick.json', 
                      'demo-job-task-high-accuracy.json', 'demo-job-task-flexible.json']:
        json_path = demo_dir / json_file
        if json_path.exists():
            if not validate_json_file(str(json_path)):
                all_valid = False
        else:
            print(f"⚠️  Optional file not found: {json_path}")
    
    # 验证结果清单
    print("\n📋 Results Manifest:")
    manifest_path = demo_dir / 'demo-results-manifest.json'
    if manifest_path.exists():
        if validate_json_file(str(manifest_path)):
            with open(manifest_path) as f:
                manifest = json.load(f)
                top_poses = manifest.get('top_9_poses', [])
                print(f"✅ Manifest contains {len(top_poses)} top poses")
        else:
            all_valid = False
    else:
        print(f"⚠️  Results manifest not found")
    
    print("\n" + "=" * 60)
    if all_valid:
        print("✅ ALL VALIDATION CHECKS PASSED")
    else:
        print("❌ SOME VALIDATION CHECKS FAILED")
    print("=" * 60)
    
    return all_valid


if __name__ == "__main__":
    success = validate_demo_data()
    sys.exit(0 if success else 1)
