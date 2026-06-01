# Data

This public release does not include the real Indiana 211-derived data files.
Food4All was built from a point-in-time Indiana 211 resource snapshot retrieved
from the Indiana 211 resource search site. Because the records contain provider
names, locations, phone numbers, email addresses, and service details, the full
snapshot and derived benchmark files are not redistributed here.

To rebuild the benchmark locally, place the deduped source CSV at:

```text
data/source/indiana211_resources_deduped.csv
```

Then run the build commands in the repository README.

For access to the data used in the paper, contact Yiyang Li at
`yli62@nd.edu`.

Synthetic format examples are provided in `data/sample/`.
