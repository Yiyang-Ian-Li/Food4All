# Indiana 211 Source Data

Food4All was built from a point-in-time Indiana 211 resource snapshot.

- Source page: https://indiana211-resource.fssa.in.gov/
- Retrieved date: 2026-05-05
- Source API used by the front end: `https://in211-api.azurewebsites.net/api/HttpTrigger_in211api_dev`
- API mode: `blobresources`

The source data is not included in the public repository because Indiana 211
resource records include provider names, locations, phone numbers, email
addresses, and service details, and the repository does not claim
redistribution rights over the full snapshot.

The expected local source file is:

```text
data/source/indiana211_resources_deduped.csv
```

For access to the benchmark data used in the paper, contact Yiyang Li at
`yli62@nd.edu`.

See `data/sample/` for synthetic examples of the expected file formats.
