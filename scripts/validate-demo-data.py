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


def validate_job_spec(json_path: str) -> bool:
    """Validate a demo job spec against the real JobRequest schema."""
    try:
        from peptide_docking.schema import JobRequest

        with open(json_path) as f:
            data = json.load(f)

        job = JobRequest(**data)
        for role in ("receptor", "peptide"):
            spec = getattr(job, role)
            if spec.source.value == "pdb" and not spec.path:
                print(f"❌ {role} source=pdb but no path: {json_path}")
                return False
        print(
            f"✅ Job spec valid: {job.job_id} "
            f"(swarms={job.docking.swarms}, top={job.output.top_complexes})"
        )
        return True
    except json.JSONDecodeError as e:
        print(f"❌ JSON parse error in {json_path}: {e}")
        return False
    except Exception as e:
        print(f"❌ Invalid job spec {json_path}: {e}")
        return False


def validate_manifest(json_path: str) -> bool:
    """Validate a real run manifest by its actual structure."""
    try:
        with open(json_path) as f:
            data = json.load(f)

        for key in ("job_id", "status", "stages", "artifacts"):
            if key not in data:
                print(f"❌ Manifest missing '{key}': {json_path}")
                return False

        stages = data["stages"]
        completed = sum(1 for s in stages if s.get("status") == "completed")
        print(
            f"✅ Manifest '{data['job_id']}': status={data['status']}, "
            f"{completed}/{len(stages)} stages completed, "
            f"{len(data['artifacts'])} artifacts"
        )
        for warning in data.get("warnings", []):
            print(f"   ⚠️  {warning}")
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
            if not validate_job_spec(str(json_path)):
                all_valid = False
        else:
            print(f"⚠️  Optional file not found: {json_path}")

    # 验证结果清单
    print("\n📋 Results Manifest:")
    manifest_path = demo_dir / 'demo-results-manifest.json'
    if manifest_path.exists():
        if not validate_manifest(str(manifest_path)):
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
