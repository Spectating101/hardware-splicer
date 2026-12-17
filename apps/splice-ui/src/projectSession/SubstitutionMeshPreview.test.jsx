import {describe,it,expect} from "vitest";
import {availableMeshes} from "./SubstitutionMeshPreview";
describe("generated preview choices",()=>{
 it("offers only retained supported meshes, not STEP files or arbitrary names",()=>{
  expect(availableMeshes({"adapter_plate.stl":{},"nominal_assembly.stl":{},"adapter_plate.step":{},"../../unsafe.stl":{}}).map(x=>x[0])).toEqual(["nominal_assembly.stl","adapter_plate.stl"]);
  expect(availableMeshes(null)).toEqual([]);
 });
});
