#!/usr/bin/env python3
"""Regression tests for scripts/check-field-consistency.py (DB <-> Backend <-> OpenAPI <-> Frontend)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import digoo_workflow

SCRIPT = Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-field-consistency.py"
CHANGE = "farm-plots"

OPENAPI_SAMPLE = """openapi: 3.1.0
info:
  title: Farm Plots API
  version: 1.0.0
paths:
  /api/plots:
    get:
      operationId: listPlots
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  code:
                    type: integer
                  data:
                    type: array
                    items:
                      type: object
                      properties:
                        id:
                          type: integer
                        plotName:
                          type: string
                        plotArea:
                          type: number
                        ownerMobile:
                          type: string
                        displayLabel:
                          type: string
    post:
      operationId: createPlot
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              properties:
                plotName:
                  type: string
                plotArea:
                  type: number
                ownerMobile:
                  type: string
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  code:
                    type: integer
                  data:
                    type: object
                    properties:
                      id:
                        type: integer
"""

DESIGN_MD_VALID = """# Detailed Design

## Design Decisions

### Implementation Slice
- Owned paths: web/src/views/plots/
- Integration paths: N/A + standalone

## Backend Detailed Design

### Data Model and Migration

```sql
CREATE TABLE farm_plot (
  id BIGINT PRIMARY KEY,
  plot_name VARCHAR(64) NOT NULL,
  plot_area DECIMAL(10, 2) NOT NULL,
  owner_tel VARCHAR(32)
);
```

### Domain Types and Methods

| Entity | Field | Type | Nullable | Constraints | DB Column / Derived Source | API Path |
|---|---|---|---|---|---|---|
| FarmPlot | id | Long | N | PK | `farm_plot.id` | `data[].id` |
| FarmPlot | plotName | String | N | len<=64 | `farm_plot.plot_name` | `data[].plotName` |
| FarmPlot | plotArea | BigDecimal | N | >0 | `farm_plot.plot_area` | `data[].plotArea` |
| FarmPlot | ownerMobile | String | Y | phone | `farm_plot.owner_tel` | `data[].ownerMobile` |
| FarmPlot | displayLabel | String | N | computed | `DERIVED(plot_name + plot_area)` | `data[].displayLabel` |
"""

SQL_VALID = """CREATE TABLE `farm_plot` (
  `id` BIGINT NOT NULL,
  `plot_name` VARCHAR(64) NOT NULL,
  `plot_area` DECIMAL(10,2) NOT NULL,
  PRIMARY KEY (`id`)
);

ALTER TABLE `farm_plot` ADD COLUMN `owner_tel` VARCHAR(32);
"""

JAVA_ENTITY_VALID = """package com.example.farm;

import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableName;

@TableName("farm_plot")
public class FarmPlotDO {
    private static final long serialVersionUID = 1L;
    private Long id;
    private String plotName;
    private Double plotArea;
    @TableField("owner_tel")
    private String ownerMobile;
    @TableField(exist = false)
    private String displayLabel;
}
"""

JAVA_DTO_VALID = """package com.example.farm;

public record PlotResponse(
    Long id,
    String plotName,
    Double plotArea,
    String ownerMobile,
    String displayLabel
) {}
"""

UI_ACTIONS_VALID = """page_id,element_id,figma_node_id,element_type,label,event,action_type,route,route_params,operation_id,handler,request_fields,response_fields,feedback,test_id,confirmation,approver,confirmed_at,notes
PAGE-001,E1,tbl-plots,lifecycle,Load,onMounted,api,,,listPlots,loadPlots,NONE,id;plotName;plotArea;ownerMobile;displayLabel,render list,TEST-001,N/A,,,
PAGE-001,E2,btn-save,button,Save,click,api,,,createPlot,submitPlot,plotName;plotArea;ownerMobile,id,toast,TEST-002,N/A,,,
"""

VUE_VALID = """<template>
  <el-table :data="rows">
    <el-table-column prop="plotName" label="Name" />
    <el-table-column prop="plotArea" label="Area" />
    <el-table-column prop="ownerMobile" label="Mobile" />
    <el-table-column prop="displayLabel" label="Summary" />
  </el-table>
  <el-form :model="form">
    <el-input v-model="form.plotName" />
    <el-input v-model="form.plotArea" />
    <el-input v-model="form.ownerMobile" />
  </el-form>
</template>
<script setup lang="ts">
const rows = ref<any[]>([]);
const form = reactive({ plotName: '', plotArea: 0, ownerMobile: '' });
async function loadPlots() {
  const res = await fetchPlots();
  rows.value = res.data.map((r: any) => ({ id: r.id, plotName: r.plotName, plotArea: r.plotArea, ownerMobile: r.ownerMobile, displayLabel: r.displayLabel }));
}
</script>
"""


def write_file(root: Path, rel: str, content: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def run_checker(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), *extra],
        capture_output=True,
        text=True,
    )


class FieldConsistencyTests(unittest.TestCase):
    def _build_valid_fullstack(self, root: Path) -> None:
        write_file(root, f"openspec/changes/{CHANGE}/api/openapi.yaml", OPENAPI_SAMPLE)
        write_file(root, f"openspec/changes/{CHANGE}/design.md", DESIGN_MD_VALID)
        write_file(root, f"openspec/changes/{CHANGE}/design/ui-actions.csv", UI_ACTIONS_VALID)
        write_file(root, "sql/V1__init.sql", SQL_VALID)
        write_file(root, "backend/src/main/java/com/example/farm/FarmPlotDO.java", JAVA_ENTITY_VALID)
        write_file(root, "backend/src/main/java/com/example/farm/PlotResponse.java", JAVA_DTO_VALID)
        write_file(root, "web/src/views/plots/PlotList.vue", VUE_VALID)

    def test_stage07_design_only_passes_and_catches_missing_inventory_or_sql_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, f"openspec/changes/{CHANGE}/api/openapi.yaml", OPENAPI_SAMPLE)
            write_file(root, f"openspec/changes/{CHANGE}/design.md", DESIGN_MD_VALID)

            ok = run_checker(root, "--design-only")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("PASSED", ok.stdout)

            # Convention-over-configuration: dropping plotArea from Field Inventory STILL PASSES
            # because inline SQL DDL declares `plot_area`.
            conv_design = DESIGN_MD_VALID.replace(
                "| FarmPlot | plotArea | BigDecimal | N | >0 | `farm_plot.plot_area` | `data[].plotArea` |\n",
                "",
            )
            write_file(root, f"openspec/changes/{CHANGE}/design.md", conv_design)
            ok_conv = run_checker(root, "--design-only")
            self.assertEqual(ok_conv.returncode, 0, ok_conv.stdout + ok_conv.stderr)
            self.assertIn("inline SQL convention", ok_conv.stdout)

            # Dropping an alias/DERIVED field (`ownerMobile` -> `owner_tel`) MUST FAIL because
            # `owner_mobile` does not exist in inline SQL DDL.
            bad_alias_design = DESIGN_MD_VALID.replace(
                "| FarmPlot | ownerMobile | String | Y | phone | `farm_plot.owner_tel` | `data[].ownerMobile` |\n",
                "",
            )
            write_file(root, f"openspec/changes/{CHANGE}/design.md", bad_alias_design)
            bad = run_checker(root, "--design-only")
            self.assertEqual(bad.returncode, 1)
            self.assertIn("ownerMobile", bad.stdout)

            # Inline SQL missing owner_tel column -> FAIL
            bad_sql_design = DESIGN_MD_VALID.replace("  owner_tel VARCHAR(32)\n", "")
            write_file(root, f"openspec/changes/{CHANGE}/design.md", bad_sql_design)
            bad2 = run_checker(root, "--design-only")
            self.assertEqual(bad2.returncode, 1)
            self.assertIn("owner_tel", bad2.stdout)

    def test_fullstack_java_sql_vue_passes_and_writes_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_valid_fullstack(root)
            res = run_checker(root)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            ev_path = root / f"openspec/changes/{CHANGE}/design/evidence/field-consistency-check.json"
            self.assertTrue(ev_path.is_file())
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
            self.assertEqual(ev["verdict"], "PASS")
            self.assertEqual(ev["summary"]["entities_checked"], 1)
            self.assertGreaterEqual(ev["summary"]["openapi_fields_checked_backend"], 5)
            self.assertGreaterEqual(ev["summary"]["ui_contract_fields_checked_frontend"], 5)

    def test_db_column_missing_for_backend_entity_field_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_valid_fullstack(root)
            # Entity declares cropVariety without matching SQL column
            write_file(
                root,
                "backend/src/main/java/com/example/farm/FarmPlotDO.java",
                JAVA_ENTITY_VALID.replace(
                    "private Double plotArea;",
                    "private Double plotArea;\n    private String cropVariety;",
                ),
            )
            res = run_checker(root)
            self.assertEqual(res.returncode, 1)
            self.assertIn("crop_variety", res.stdout)

    def test_backend_dto_casing_drift_against_openapi_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_valid_fullstack(root)
            # Backend DTO uses plotname instead of plotName
            write_file(
                root,
                "backend/src/main/java/com/example/farm/PlotResponse.java",
                JAVA_DTO_VALID.replace("String plotName,", "String plotname,"),
            )
            res = run_checker(root)
            self.assertEqual(res.returncode, 1)
            self.assertIn("plotName", res.stdout)
            self.assertIn("plotname", res.stdout)

    def test_frontend_snake_case_drift_and_undeclared_prop_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_valid_fullstack(root)
            # Frontend uses plot_area instead of plotArea and adds undeclared prop="ghostCol"
            write_file(
                root,
                "web/src/views/plots/PlotList.vue",
                VUE_VALID.replace('prop="plotArea"', 'prop="plot_area"').replace(
                    '<el-table-column prop="displayLabel" label="Summary" />',
                    '<el-table-column prop="displayLabel" label="Summary" />\n    <el-table-column prop="ghostCol" label="Ghost" />',
                ),
            )
            res = run_checker(root)
            self.assertEqual(res.returncode, 1)
            self.assertIn("plot_area", res.stdout)
            self.assertIn("ghostCol", res.stdout)

    def test_python_sqlalchemy_pydantic_and_aliases_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, f"openspec/changes/{CHANGE}/api/openapi.yaml", OPENAPI_SAMPLE)
            write_file(
                root,
                f"openspec/changes/{CHANGE}/design/field-aliases.json",
                json.dumps({"api_to_frontend": {"ownerMobile": "phoneText"}}),
            )
            write_file(root, f"openspec/changes/{CHANGE}/design/ui-actions.csv", UI_ACTIONS_VALID)
            write_file(root, "sql/init.sql", SQL_VALID)
            write_file(
                root,
                "backend/models.py",
                'class PlotModel(Base):\n'
                '    __tablename__ = "farm_plot"\n'
                '    id = Column(Integer, primary_key=True)\n'
                '    plot_name = Column(String)\n'
                '    plot_area = Column(Float)\n'
                '    owner_mobile = Column("owner_tel", String)\n\n'
                'class PlotOut(BaseModel):\n'
                '    id: int\n'
                '    plot_name: str = Field(alias="plotName")\n'
                '    plot_area: float = Field(alias="plotArea")\n'
                '    owner_mobile: str = Field(alias="ownerMobile")\n'
                '    display_label: str = Field(alias="displayLabel")\n',
            )
            write_file(
                root,
                "web/src/views/plots/PlotList.vue",
                VUE_VALID.replace("ownerMobile", "phoneText"),
            )
            res = run_checker(root)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_independent_mode_enforces_distinct_identities(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._build_valid_fullstack(root)
            same = run_checker(root, "--independent", "--identity", "bot", "--builder-identity", "bot")
            self.assertEqual(same.returncode, 2)

            ok = run_checker(root, "--independent", "--identity", "verifier-1", "--builder-identity", "builder-1")
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            indep = root / f"openspec/changes/{CHANGE}/design/evidence/independent-field-consistency-check.json"
            self.assertTrue(indep.is_file())
            ev = json.loads(indep.read_text(encoding="utf-8"))
            self.assertTrue(ev["independent"])
            self.assertEqual(ev["verifier_identity"], "verifier-1")

    def test_no_api_scope_returns_na_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_file(root, f"openspec/changes/{CHANGE}/api/openapi.yaml", "openapi: 3.1.0\nx-api-scope: none\npaths: {}\n")
            res = run_checker(root)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("N/A", res.stdout)


if __name__ == "__main__":
    unittest.main()
