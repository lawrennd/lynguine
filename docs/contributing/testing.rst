Testing Guidelines
==================

Testing is an integral part of our development process. Here's how you can run and write tests for the project.

Running Tests
-------------

To run the test suite, use the following command from the project's root directory:

.. code-block:: bash

    uv run pytest

This will execute all the tests and display the results.

Writing Tests
-------------

When contributing new features or fixes, include corresponding tests. We use pytest as our testing framework.

- Write clear, concise tests.
- Ensure tests cover both successful and failure cases.
- Follow the naming conventions: test functions should start with `test_`.

Test Coverage
-------------

Aim to maintain or increase the test coverage with your contributions. You can check the coverage report generated after running the tests.

Core config modules sit under every flow load. CIP-0017 added tests that
call the production methods in ``lynguine.config.context`` and
``lynguine.config.interface`` (credential expansion, inherit merge,
loader error paths) rather than mocking those methods away. New config
behaviour should keep that coverage.

CI uploads coverage from the full Python 3.12 job. Optional extras skip
when the extra is missing; see :doc:`setup`.

Continuous Integration
----------------------

All pull requests will undergo automated testing through our CI pipeline. Ensure your changes pass these tests before requesting a review.
