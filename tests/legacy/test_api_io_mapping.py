#!/usr/bin/env python3
"""Regression tests for scripts/check-api-io-mapping.py, including DB read-after-write closure."""
import subprocess
import sys
import tempfile
from pathlib import Path

import digoo_workflow

CHECKER = Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-api-io-mapping.py"

MAPPING_HEADER = (
    "operation_id,sequence,io_id,required,transaction_scope,failure_handling,"
    "test_ids,no_io_reason,approved_by,notes\n"
)
CATALOG_HEADER = (
    "io_id,io_type,resource_or_client,operation,input_contract,output_contract,"
    "transaction_or_consistency,timeout_ms,retry_policy,idempotency,"
    "errors_and_mapping,observability,test_ids,notes\n"
)


def run_checker(openapi_yaml, mapping_rows, catalog_rows, strict=True):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        oa = d / "openapi.yaml"
        mp = d / "api-io-mapping.csv"
        ct = d / "io-catalog.csv"
        oa.write_text(openapi_yaml, encoding="utf-8")
        mp.write_text(MAPPING_HEADER + "\n".join(mapping_rows) + "\n", encoding="utf-8")
        ct.write_text(CATALOG_HEADER + "\n".join(catalog_rows) + "\n", encoding="utf-8")
        cmd = [sys.executable, str(CHECKER), str(oa), str(mp), str(ct)]
        if strict:
            cmd.append("--strict")
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


ORG_OPENAPI = """openapi: 3.1.0
info: {title: Org Test, version: 1.0.0}
paths:
  /orgs:
    get:
      operationId: listOrganizations
      responses: {"200": {description: OK}}
  /orgs/{id}/members:
    post:
      operationId: addOrganizationMembers
      responses: {"200": {description: OK}}
x-api-scope: defined
"""


def test_unclosed_join_table_fails_default_and_strict():
    mapping = [
        "listOrganizations,1,IO-DB-ORG-TREE,Y,TX-READ,map error,TEST-006,,,read orgs",
        "addOrganizationMembers,1,IO-DB-ORG-MEMBER-UPSERT,Y,TX-WRITE,map error,TEST-006,,,bind members",
    ]
    catalog = [
        "IO-DB-ORG-TREE,DB,system_organization,select tree by enterprise,enterpriseId,OrgRows,read committed,3000,none,read-only,err,none,TEST-006,",
        "IO-DB-ORG-MEMBER-UPSERT,DB,system_org_member,bind members,MemberWrite,rows,single transaction,3000,none,unique org+user,err,audit,TEST-006,",
    ]
    res_strict = run_checker(ORG_OPENAPI, mapping, catalog, strict=True)
    assert res_strict.returncode == 1, f"expected strict failure, got {res_strict.returncode}: {res_strict.stdout}"
    assert "system_org_member" in res_strict.stdout, res_strict.stdout
    assert "IO-DB-ORG-MEMBER-UPSERT" in res_strict.stdout, res_strict.stdout
    assert "addOrganizationMembers" in res_strict.stdout, res_strict.stdout

    # Standalone default invocation must agree with check-design-assets.sh --strict.
    res_default = run_checker(ORG_OPENAPI, mapping, catalog, strict=False)
    assert res_default.returncode == 1, (
        f"expected default failure (consistent with --strict), got {res_default.returncode}: "
        f"{res_default.stdout}"
    )
    assert "ERROR:" in res_default.stdout and "system_org_member" in res_default.stdout, res_default.stdout
    assert res_default.returncode == res_strict.returncode


def test_closed_join_table_passes_strict():
    mapping = [
        "listOrganizations,1,IO-DB-ORG-TREE,Y,TX-READ,map error,TEST-006,,,read orgs",
        "listOrganizations,2,IO-DB-ORG-MEMBER-LIST,Y,TX-READ,map error,TEST-022,,,read bound memberIds",
        "addOrganizationMembers,1,IO-DB-ORG-MEMBER-UPSERT,Y,TX-WRITE,map error,TEST-006,,,bind members",
    ]
    catalog = [
        "IO-DB-ORG-TREE,DB,system_organization,select tree by enterprise,enterpriseId,OrgRows,read committed,3000,none,read-only,err,none,TEST-006,",
        "IO-DB-ORG-MEMBER-LIST,DB,system_org_member,select member ids by org,enterpriseId,MemberIdRows,read committed,3000,none,read-only,err,none,TEST-022,",
        "IO-DB-ORG-MEMBER-UPSERT,DB,system_org_member,bind members,MemberWrite,rows,single transaction,3000,none,unique org+user,err,audit,TEST-006,",
    ]
    res = run_checker(ORG_OPENAPI, mapping, catalog, strict=True)
    assert res.returncode == 0, f"expected pass, got {res.returncode}: {res.stdout}\n{res.stderr}"


def test_composite_multi_table_read_closes_both_tables():
    openapi = """openapi: 3.1.0
info: {title: Audit Test, version: 1.0.0}
paths:
  /audit:
    get:
      operationId: listAuditLogs
      responses: {"200": {description: OK}}
  /login:
    post:
      operationId: login
      responses: {"200": {description: OK}}
x-api-scope: defined
"""
    mapping = [
        "listAuditLogs,1,IO-DB-LOG-QUERY,Y,TX-READ,map error,TEST-017,,,query logs",
        "login,1,IO-DB-AUDIT-INSERT,Y,TX-WRITE,map error,TEST-001,,,op log",
        "login,2,IO-DB-LOGIN-INSERT,Y,TX-WRITE,map error,TEST-001,,,login log",
    ]
    catalog = [
        "IO-DB-AUDIT-INSERT,DB,system_operation_log,append operation log,AuditWrite,rows,single tx,3000,none,append-only,none,audit,TEST-004,",
        "IO-DB-LOGIN-INSERT,DB,system_login_log,append login log,LoginWrite,rows,single tx,3000,none,append-only,none,audit,TEST-001,",
        "IO-DB-LOG-QUERY,DB,system_operation_log/system_login_log,paged query by type,LogQuery,LogRows,read committed,3000,none,read-only,err,none,TEST-017,",
    ]
    res = run_checker(openapi, mapping, catalog, strict=True)
    assert res.returncode == 0, f"expected composite read to close both tables: {res.stdout}"


def test_write_only_and_read_in_opt_out_justifications():
    mapping = [
        "listOrganizations,1,IO-DB-ORG-TREE,Y,TX-READ,map error,TEST-006,,,read orgs",
        "addOrganizationMembers,1,IO-DB-ORG-MEMBER-UPSERT,Y,TX-WRITE,map error,TEST-006,,,bind members",
    ]
    # Valid write-only justification
    catalog_wo = [
        "IO-DB-ORG-TREE,DB,system_organization,select tree by enterprise,enterpriseId,OrgRows,read committed,3000,none,read-only,err,none,TEST-006,",
        "IO-DB-ORG-MEMBER-UPSERT,DB,system_org_member,bind members,MemberWrite,rows,single transaction,3000,none,unique org+user,err,audit,TEST-006,write-only: consumed by downstream HR sync job",
    ]
    res_wo = run_checker(ORG_OPENAPI, mapping, catalog_wo, strict=True)
    assert res_wo.returncode == 0, f"expected valid write-only opt-out to pass: {res_wo.stdout}"

    # Valid read-in justification
    catalog_ri = [
        "IO-DB-ORG-TREE,DB,system_organization,select tree by enterprise,enterpriseId,OrgRows,read committed,3000,none,read-only,err,none,TEST-006,",
        "IO-DB-ORG-MEMBER-UPSERT,DB,system_org_member,bind members,MemberWrite,rows,single transaction,3000,none,unique org+user,err,audit,TEST-006,read-in: directory-sync / listMembers",
    ]
    res_ri = run_checker(ORG_OPENAPI, mapping, catalog_ri, strict=True)
    assert res_ri.returncode == 0, f"expected valid read-in opt-out to pass: {res_ri.stdout}"

    res_ri_default = run_checker(ORG_OPENAPI, mapping, catalog_ri, strict=False)
    assert res_ri_default.returncode == 0, (
        f"expected valid read-in opt-out to pass in default mode: {res_ri_default.stdout}"
    )

    # Placeholder justification must fail strict and default.
    catalog_bad = [
        "IO-DB-ORG-TREE,DB,system_organization,select tree by enterprise,enterpriseId,OrgRows,read committed,3000,none,read-only,err,none,TEST-006,",
        "IO-DB-ORG-MEMBER-UPSERT,DB,system_org_member,bind members,MemberWrite,rows,single transaction,3000,none,unique org+user,err,audit,TEST-006,write-only: TODO",
    ]
    res_bad = run_checker(ORG_OPENAPI, mapping, catalog_bad, strict=True)
    assert res_bad.returncode == 1, f"expected placeholder write-only to fail: {res_bad.stdout}"
    res_bad_default = run_checker(ORG_OPENAPI, mapping, catalog_bad, strict=False)
    assert res_bad_default.returncode == 1, (
        f"expected placeholder write-only to fail in default mode: {res_bad_default.stdout}"
    )


def test_non_db_writes_not_falsely_flagged():
    openapi = """openapi: 3.1.0
info: {title: Non-DB Test, version: 1.0.0}
paths:
  /sms:
    post:
      operationId: sendSmsCode
      responses: {"200": {description: OK}}
x-api-scope: defined
"""
    mapping = [
        "sendSmsCode,1,IO-REDIS-RATE-LIMIT,Y,cache/atomic,map error,TEST-001,,,rate limit",
        "sendSmsCode,2,IO-EXT-SMS-SEND,Y,external,map error,TEST-001,,,send sms",
        "sendSmsCode,3,IO-MQ-PUBLISH-001,Y,outbox,map error,TEST-001,,,publish event",
    ]
    catalog = [
        "IO-REDIS-RATE-LIMIT,CACHE,redis sms rate,incr with 60s window,RateKey,Count,atomic incr,1000,none,counter,err,metric,TEST-002,",
        "IO-EXT-SMS-SEND,EXTERNAL,SmsSender,send verification sms,SmsMessage,SendResult,no tx,5000,1,requestId,err,log,TEST-002,",
        "IO-MQ-PUBLISH-001,MQ_PUBLISH,OutboxPublisher,publishSmsSent,Event,ack,outbox,1000,backoff,dedupe,err,metric,TEST-002,",
    ]
    res = run_checker(openapi, mapping, catalog, strict=True)
    assert res.returncode == 0, f"non-DB writes should not trigger DB closure error: {res.stdout}"


def main():
    tests = [
        test_unclosed_join_table_fails_default_and_strict,
        test_closed_join_table_passes_strict,
        test_composite_multi_table_read_closes_both_tables,
        test_write_only_and_read_in_opt_out_justifications,
        test_non_db_writes_not_falsely_flagged,
    ]
    for fn in tests:
        fn()
        print(f"PASS: {fn.__name__}")
    print(f"All {len(tests)} API→IO mapping closure tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
