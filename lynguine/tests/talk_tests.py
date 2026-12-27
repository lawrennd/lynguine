
import yaml
import unittest


import lynguine.talk as nt

    

class TalkTests(unittest.TestCase):
    def test_talk_field(self):
        """talk_tests: Test the talk_field"""
        
        filename = "my_yaml_file.yml"
        testdict = {'cat': 'dog',
                    'butcher': 'baker',
                    'candlestick': 'maker'}
        
        with open(filename, 'w') as file:
            yaml.dump(testdict, file)
        for key, item in testdict.items():
            self.assertTrue(nt.talk_field(key, filename)==item)
